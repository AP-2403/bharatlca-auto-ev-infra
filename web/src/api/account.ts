// Typed client for personal settings (/me/*), the admin console (/admin/*) and the public site banner (/site/banner).
// Written by hand from the agreed contract (roles, settings and admin console design §5), so the settings page did
// not have to wait for generated types; once contracts/api/openapi.yaml carries these routes, `npm run api:types`
// can replace the shapes below.
// Unlike api/client.ts `request`, every call here also accepts an empty answer (204 No Content).
import { API_BASE, request } from './client'

// ---------------------------------------------------------------- shapes
export type Role = 'user' | 'editor' | 'admin'
export type ThemePref = 'light' | 'dark' | 'system'
export type Density = 'comfortable' | 'compact'
export type PageSize = 25 | 50 | 100 | 200
export type NumberFormat = 'indian' | 'international'
export type TimeZonePref = 'Asia/Kolkata' | 'UTC' | 'local'
export type StartPage = '/db' | '/db/search' | '/db/query' | '/db/visualize' | '/tools'

/** Personal settings saved on the account (PUT /me/prefs). Every key is optional: a missing key has its default. */
export type Prefs = {
  theme?: ThemePref
  density?: Density
  page_size?: PageSize
  number_format?: NumberFormat
  time_zone?: TimeZonePref
  start_page?: StartPage
  /** default row limit of the query console, 10..1000 */
  query_limit?: number
}

export type Profile = {
  id: number
  email: string
  name: string
  role: Role
  provider: 'password' | 'google'
  created_at: string | null
  last_login_at: string | null
  has_password: boolean
  can_write: boolean
  can_approve: boolean
}

export type MySession = {
  /** opaque: the first 12 hex characters of the session's hash */
  id: string
  current: boolean
  created_at: string | null
  last_seen_at: string | null
  expires_at: string | null
  user_agent: string | null
  ip: string | null
}

export type SavedQuery = { id: number; name: string; sql: string; created_at: string | null; updated_at: string | null }

export type ApiToken = {
  id: number
  name: string
  prefix: string
  created_at: string | null
  expires_at: string | null
  last_used_at: string | null
  revoked: boolean
}
/** The answer to creating a token: the only time the token itself is sent. */
export type NewToken = { id: number; name: string; prefix: string; expires_at: string; token: string }
export const TOKEN_DAYS = [7, 30, 90, 365] as const
export type TokenDays = (typeof TOKEN_DAYS)[number]

export type AdminUser = {
  id: number
  email: string
  name: string
  role: Role
  provider: 'password' | 'google'
  disabled: boolean
  created_at: string | null
  last_login_at: string | null
  /** active sessions */
  sessions: number
}

export type AdminSession = {
  id: string
  user_id: number | null
  user_label: string | null
  role: string
  created_at: string | null
  last_seen_at: string | null
  expires_at: string | null
  ip: string | null
  user_agent: string | null
  /** the session this browser is using */
  current?: boolean
}

export type Banner = { on: boolean; text: string; tone: 'info' | 'warning' }
export type SettingValue = boolean | number | string | Banner

/** One site setting as GET /admin/settings describes it (api/settings.py describe()). */
export type Setting = {
  key: string
  type: 'bool' | 'int' | 'choice' | 'banner'
  label: string
  help: string
  group: string
  value: SettingValue
  default: SettingValue
  min?: number | null
  max?: number | null
  choices?: string[]
  max_length?: number
  updated_at?: string | null
  updated_by_label?: string | null
}

export type AuthEvent = {
  id: number
  at: string
  actor_label: string | null
  action: string
  target: string | null
  detail: Record<string, unknown> | null
  ip: string | null
}
export type EventPage = { total: number; rows: AuthEvent[]; actions?: string[] }

export type DatabaseInfo = {
  postgres_version: string
  database_size_bytes: number
  /** rows_estimate: from the last ANALYZE, or counted when the table was never analysed */
  tables: { schema: string; name: string; rows_estimate: number | null; size_bytes: number }[]
  connections: { total: number; active: number; explorer?: number; max?: number } | number | null
  migrations_applied: string[]
  reader_logins?: { public?: boolean } & Record<string, unknown>
  release?: { version?: string | null; doi?: string | null; data_hash?: string | null } | null
  engine_cache?: unknown
}

export type MaintenanceAction = 'refresh-engine' | 'clear-showcase' | 'expire-sessions' | 'prune-log' | 'update-statistics'

// ---------------------------------------------------------------- transport
// The shared transport (api/client.ts request): one place decides the address, the cookie, errors and the 401 report.
const call = <T,>(path: string, method = 'GET', body?: unknown): Promise<T> =>
  request<T>(path, { method, ...(body === undefined ? {} : { json: body }) })

const qs = (o: Record<string, string | number | undefined | null>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
const enc = encodeURIComponent

// ---------------------------------------------------------------- personal (/me): any account, never a guest
export const me = {
  profile: () => call<Profile>('/me/profile'),
  rename: (name: string) => call<Profile>('/me/profile', 'PATCH', { name }),
  /** `current` is left out for a Google account that has no password yet. */
  changePassword: (body: { current?: string; new: string }) => call<void>('/me/password', 'POST', body),
  sessions: () => call<MySession[]>('/me/sessions'),
  endSession: (id: string) => call<void>(`/me/sessions/${enc(id)}`, 'DELETE'),
  endOtherSessions: () => call<{ revoked: number }>('/me/sessions/revoke-others', 'POST'),
  prefs: () => call<Prefs>('/me/prefs'),
  savePrefs: (prefs: Prefs) => call<Prefs>('/me/prefs', 'PUT', prefs),
  queries: () => call<SavedQuery[]>('/me/queries'),
  saveQuery: (body: { name: string; sql: string }) => call<SavedQuery>('/me/queries', 'POST', body),
  updateQuery: (id: number, body: { name?: string; sql?: string }) => call<SavedQuery>(`/me/queries/${id}`, 'PUT', body),
  deleteQuery: (id: number) => call<void>(`/me/queries/${id}`, 'DELETE'),
  tokens: () => call<ApiToken[]>('/me/tokens'),
  createToken: (body: { name: string; days: TokenDays }) => call<NewToken>('/me/tokens', 'POST', body),
  revokeToken: (id: number) => call<void>(`/me/tokens/${id}`, 'DELETE'),
  exportData: () => call<unknown>('/me/export'),
  deleteAccount: (body: { password?: string; confirm: 'DELETE' }) => call<void>('/me', 'DELETE', body),
}

// ---------------------------------------------------------------- administration (/admin): admins only
export const admin = {
  users: (q: { q?: string; role?: string; status?: string } = {}) => call<AdminUser[]>(`/admin/users${qs(q)}`),
  addUser: (body: { email: string; name: string; role: Role; password?: string }) =>
    call<{ user: AdminUser; temp_password?: string | null }>('/admin/users', 'POST', body),
  updateUser: (id: number, body: { role?: Role; disabled?: boolean; name?: string }) => call<AdminUser>(`/admin/users/${id}`, 'PATCH', body),
  resetPassword: (id: number) => call<{ temp_password: string }>(`/admin/users/${id}/reset-password`, 'POST'),
  deleteUser: (id: number) => call<void>(`/admin/users/${id}`, 'DELETE'),
  sessions: () => call<AdminSession[]>('/admin/sessions'),
  endSession: (id: string) => call<void>(`/admin/sessions/${enc(id)}`, 'DELETE'),
  settings: () => call<Setting[]>('/admin/settings'),
  saveSettings: (values: Record<string, SettingValue | null>) => call<Setting[]>('/admin/settings', 'PUT', values),
  /** `exclude` leaves out one action (or every action that starts with it and a dot), on the server. */
  events: (q: { action?: string; q?: string; limit?: number; offset?: number; exclude?: string } = {}) => call<EventPage>(`/admin/events${qs(q)}`),
  database: () => call<DatabaseInfo>('/admin/database'),
  maintenance: (action: MaintenanceAction) => call<{ done: boolean; detail?: string }>(`/admin/maintenance/${action}`, 'POST'),
  exportUrl: (table: string) => `${API_BASE}/admin/export/${enc(table)}.csv`,
}

// ---------------------------------------------------------------- public
export const site = {
  banner: () => call<Banner>('/site/banner'),
}
