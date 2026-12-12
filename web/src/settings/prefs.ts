/*
Personal display settings in force on this page: density, rows per page, number format, time zone, start page and
the query console's row limit (theme lives in theme.ts). An account keeps them on the server (GET/PUT /me/prefs,
carried on /auth/me as user.prefs); a guest or a visitor keeps them in this browser only. AuthContext calls
applyPrefs() whenever they change, so formatters anywhere (db/shared.tsx) can read them without a React context.

Assumptions (Roles, settings and administration):
  A-AUTH-16  How the web app applies personal settings. A setting not chosen has its default: theme follows the
             device, comfortable density, 50 rows per page, Indian number grouping (12,34,567), dates in the
             device's own time zone, start page /db, query console limit 1,000 rows. An account's settings come from
             the server and win over this browser's; the theme is also kept in this browser so the first paint is
             right before the account loads. A guest's settings stay in this browser (localStorage) and are never
             sent. Only counts and dates follow the number format and time zone; values inside data tables are shown
             as stored. The start page is used only when sign-in was not asked for by a page (?next=). A size or
             limit in a shared link wins over the person's own default. Write buttons for adding data are disabled
             for non-admins while read-only maintenance is on (/auth/config read_only, read when the app loads and
             after an admin changes it here); the API refuses those writes anyway (A-AUTH-13).
*/
import type { Density, NumberFormat, PageSize, Prefs, StartPage, ThemePref, TimeZonePref } from '../api/account'

export type { Prefs }
export type FullPrefs = Required<Prefs>

export const PREF_DEFAULTS: FullPrefs = {
  theme: 'system',
  density: 'comfortable',
  page_size: 50,
  number_format: 'indian',
  time_zone: 'local',
  start_page: '/db',
  query_limit: 1000,
}

export const PAGE_SIZES: PageSize[] = [25, 50, 100, 200]
export const START_PAGES: { value: StartPage; label: string }[] = [
  { value: '/db', label: 'Database home' },
  { value: '/db/search', label: 'Search' },
  { value: '/db/query', label: 'Query' },
  { value: '/db/visualize', label: 'Charts' },
  { value: '/tools', label: 'Calculator' },
]
export const TIME_ZONES: { value: TimeZonePref; label: string }[] = [
  { value: 'local', label: 'This device’s time zone' },
  { value: 'Asia/Kolkata', label: 'India (IST)' },
  { value: 'UTC', label: 'UTC' },
]
/** The longest name an account may have (api/account.py NAME_MAX): every name box uses this one number. */
export const NAME_MAX = 80
export const QUERY_LIMIT_MIN = 10
export const QUERY_LIMIT_MAX = 1000

const pick = <T,>(v: unknown, ok: readonly T[], fallback: T): T => (ok.includes(v as T) ? (v as T) : fallback)

/** Any object as complete, valid prefs: unknown keys are dropped and bad values fall back to the default. */
export function normalize(p: unknown): FullPrefs {
  const o = (p && typeof p === 'object' ? p : {}) as Record<string, unknown>
  const d = PREF_DEFAULTS
  const ql = Number(o.query_limit)
  return {
    theme: pick<ThemePref>(o.theme, ['light', 'dark', 'system'], d.theme),
    density: pick<Density>(o.density, ['comfortable', 'compact'], d.density),
    page_size: pick<PageSize>(o.page_size, PAGE_SIZES, d.page_size),
    number_format: pick<NumberFormat>(o.number_format, ['indian', 'international'], d.number_format),
    time_zone: pick<TimeZonePref>(o.time_zone, TIME_ZONES.map((t) => t.value), d.time_zone),
    start_page: pick<StartPage>(o.start_page, START_PAGES.map((s) => s.value), d.start_page),
    query_limit: Number.isInteger(ql) && ql >= QUERY_LIMIT_MIN && ql <= QUERY_LIMIT_MAX ? ql : d.query_limit,
  }
}

// ---------------------------------------------------------------- in force on this page
let current: FullPrefs = { ...PREF_DEFAULTS }

export function currentPrefs(): FullPrefs { return current }

/** Put prefs in force: the formatters follow at once, density through data-density on <html> (db/db.css). */
export function applyPrefs(p: Prefs | null | undefined): FullPrefs {
  current = normalize(p)
  if (typeof document !== 'undefined') {
    const root = document.documentElement
    if (current.density === 'compact') root.setAttribute('data-density', 'compact')
    else root.removeAttribute('data-density')
  }
  return current
}

/** en-IN groups as 12,34,567 (lakh, crore); en-US as 1,234,567. */
export function numberLocale(): 'en-IN' | 'en-US' {
  return current.number_format === 'international' ? 'en-US' : 'en-IN'
}

/** The IANA zone dates are shown in, or undefined for this device's own zone. */
export function displayTimeZone(): string | undefined {
  return current.time_zone === 'local' ? undefined : current.time_zone
}

// ---------------------------------------------------------------- kept in this browser (guests, visitors)
const KEY = 'bharatlca.prefs'

export function localPrefs(): Prefs {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? '{}') as unknown
    const o = (v && typeof v === 'object' ? v : {}) as Record<string, unknown>
    const full = normalize(o)
    // only what was chosen, so a later change of a default still reaches this browser
    return Object.fromEntries(Object.keys(full).filter((k) => k in o && k !== 'theme').map((k) => [k, full[k as keyof FullPrefs]])) as Prefs
  } catch { return {} }
}

export function saveLocalPrefs(p: Prefs): void {
  try {
    const { theme: _theme, ...rest } = p          // the theme has its own key (theme.ts)
    localStorage.setItem(KEY, JSON.stringify(rest))
  } catch { /* storage blocked: kept for this visit only */ }
}
