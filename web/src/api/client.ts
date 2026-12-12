// Typed API client. Types are generated from the frozen contract:
//   npm run api:types   (contracts/api/openapi.yaml -> src/api/schema.d.ts)
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type Distribution = Schemas['Distribution']
export type DQBadge = Schemas['DQBadge']
export type Scenario = Schemas['Scenario']
// Request-side scenario: the contract gives every field but state and purchase_year a server default.
export type ScenarioIn = Pick<Scenario, 'state' | 'purchase_year'> & Partial<Scenario>
export type AssessIn = { vehicle_id: string; scenario: ScenarioIn; uncertainty?: boolean; n_runs?: number }
export type CompareIn = {
  alternatives: { label: string; vehicle_id: string; scenario: ScenarioIn }[]
  grid_scenarios?: Schemas['GridScenario'][]
  n_runs?: number
  seed?: number
}
export type QualitySummary = Schemas['QualitySummary']
export type Trace = Schemas['Trace']
export type TemplateKind = 'process' | 'bom' | 'grid'
export type SourceItem = { id: string; title: string; publisher?: string; layer?: string; tier: number; licence: string; url?: string; status: string }
/** GET /showcase: the only data the public landing page shows (signed out or in). Written by hand from the agreed
 *  shape: the same JSON as GET /db/tables, GET /sources, a six-row preview of the process table, and one traced
 *  value (null when no value is signed off with its page and quoted text). */
export type Showcase = {
  tables: Schemas['DbTableSummary'][]
  sources: SourceItem[]
  preview: Schemas['DbRows'] | null
  trace: Trace | null
}

export const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** FastAPI sends a string, or for a validation error a list of {loc, msg}: turn either into one readable line. */
function detailText(d: unknown): string | null {
  if (typeof d === 'string') return d
  if (Array.isArray(d)) {
    const msgs = d.map((e) => (e && typeof e === 'object' && 'msg' in e ? String((e as { msg: unknown }).msg) : '')).filter(Boolean)
    return msgs.length ? msgs.join('; ') : null
  }
  return null
}

// ---------------------------------------------------------------- session expiry
// Reading needs a session (A-AUTH-07, api/auth.py). When a data call answers 401 the session has ended (expired,
// signed out in another tab, server restarted): the app forgets the user (auth/AuthContext.tsx), so the route
// guard sends the person to /login and back here afterwards. A 401 from /auth/* is part of signing in (a wrong
// password, say) and is not reported.
const sessionEvents = new EventTarget()
const ENDED = 'session-ended'

/** Calls fn whenever a data call answers 401. Returns a function that stops listening. */
export function onSessionEnded(fn: () => void): () => void {
  sessionEvents.addEventListener(ENDED, fn)
  return () => sessionEvents.removeEventListener(ENDED, fn)
}

/** Reports a 401 from any path outside /auth/ (used by every fetch in src/api). */
export function noteStatus(path: string, status: number): void {
  if (status === 401 && !path.startsWith('/auth/')) sessionEvents.dispatchEvent(new Event(ENDED))
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // credentials: the session cookie (api/auth.py) goes with every request, so the API knows who may write
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    ...init,
  })
  noteStatus(path, res.status)
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }))
    throw new ApiError(res.status, detailText(body.detail) ?? res.statusText)
  }
  return res.json() as Promise<T>
}

/** A filled template file and its kind, as a multipart form (the browser sets the boundary). */
async function upload<T>(path: string, kind: TemplateKind, file: File): Promise<T> {
  const fd = new FormData()
  fd.append('kind', kind)
  fd.append('file', file)
  const res = await fetch(`${API_BASE}${path}`, { method: 'POST', body: fd, credentials: 'include' })
  noteStatus(path, res.status)
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }))
    throw new ApiError(res.status, detailText(body.detail) ?? res.statusText)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<{ status: string }>('/health'),
  states: () => request<Schemas['State'][]>('/states'),
  vehicles: (caseId: 'CS-A' | 'e-3W' | 'all' = 'CS-A') =>
    request<Schemas['VehicleSummary'][]>(`/vehicles?case=${encodeURIComponent(caseId)}`),
  vehicle: (id: string) => request<Schemas['Vehicle']>(`/vehicles/${encodeURIComponent(id)}`),
  gridFactors: (q: { state?: string; year_from?: number; year_to?: number; scenario?: string; basis?: string }) =>
    request<Schemas['GridFactor'][]>(
      `/grid/factors?${new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]))}`,
    ),
  qualitySummary: () => request<QualitySummary>('/quality/summary'),
  qualityGaps: (q: { case_study?: 'CS-A' | 'CS-B'; top?: number } = {}) =>
    request<Schemas['DataGap'][]>(`/quality/gaps?${new URLSearchParams(Object.entries(q).map(([k, v]) => [k, String(v)]))}`),
  processes: (q: string, source?: string) =>
    request<Schemas['ProcessSummary'][]>(`/provenance/processes?q=${encodeURIComponent(q)}${source ? `&source=${encodeURIComponent(source)}` : ''}&limit=200`),
  process: (id: string) => request<Schemas['ProcessDetail']>(`/provenance/process/${encodeURIComponent(id)}`),
  signoffStatus: () => request<paths['/provenance/signoff']['get']['responses']['200']['content']['application/json']>('/provenance/signoff'),
  // write routes record the signed-in admin (A-C-03): no name goes in the body
  signoff: (body: { source_id: string; note?: string | null }) =>
    request<{ values_approved: number; reviewer?: string }>('/provenance/signoff', { method: 'POST', body: JSON.stringify(body) }),
  trace: (exchangeId: number) => request<Trace>(`/provenance/exchange/${exchangeId}`),
  assess: (body: AssessIn) =>
    request<Schemas['AssessResult']>('/assess', { method: 'POST', body: JSON.stringify(body) }),
  compare: (body: CompareIn) =>
    request<Schemas['CompareResult']>('/compare', { method: 'POST', body: JSON.stringify(body) }),
  map: (body: { metric: 'grid_ef' | 'bev_minus_alt' | 'p_bev_lower'; year: number; alt_vehicle_id?: string;
    bev_vehicle_id?: string; scenario?: ScenarioIn }) =>
    request<Schemas['MapResult']>('/map', { method: 'POST', body: JSON.stringify(body) }),
  battery: (body: Partial<Schemas['BatteryRequest']>) =>
    request<Schemas['BatteryResult']>('/battery', { method: 'POST', body: JSON.stringify(body) }),
  submissions: (status?: string) =>
    request<Schemas['Submission'][]>(`/contribute${status ? `?status=${status}` : ''}`),
  submission: (id: number) => request<Schemas['Submission']>(`/contribute/${id}`),
  contribute: (kind: TemplateKind, file: File) => upload<Schemas['Submission']>('/contribute', kind, file),
  /** Steps 2-3 of a filled file without saving; the answer carries the payload read from it. */
  contributeCheckFile: (kind: TemplateKind, file: File) => upload<Schemas['ContributeCheck']>('/contribute/check', kind, file),
  /** Template of one submission (admins only: not yet public, A-DB-02). */
  submissionPayload: (id: number) => request<Schemas['Submission']>(`/contribute/${id}/payload`),
  contributeOptions: () => request<Schemas['ContributeOptions']>('/contribute/options'),
  /** Steps 2-3 without saving anything. */
  contributeCheck: (kind: TemplateKind, payload: object) =>
    request<Schemas['ContributeCheck']>('/contribute/check', { method: 'POST', body: JSON.stringify({ kind, payload }) }),
  contributeJson: (kind: TemplateKind, payload: object) =>
    request<Schemas['Submission']>('/contribute/json', { method: 'POST', body: JSON.stringify({ kind, payload }) }),
  decide: (id: number, body: { decision: 'approve' | 'reject'; dq_score?: number | null; note?: string | null }) =>
    request<Schemas['Submission']>(`/contribute/${id}/decision`, { method: 'POST', body: JSON.stringify(body) }),
  releases: () => request<Schemas['Release'][]>('/releases'),
  release: (body: { version?: string | null; notes?: string | null }) =>
    request<Schemas['Release']>('/releases', { method: 'POST', body: JSON.stringify(body) }),
  templateUrl: (kind: string) => `${API_BASE}/templates/${kind}`,
  release_: () => request<Schemas['Release']>('/meta/release'),
  sources: () => request<SourceItem[]>('/sources'),
  /** Public: what the landing page shows, without a sign-in. */
  showcase: () => request<Showcase>('/showcase'),
  url: (path: string) => `${API_BASE}${path}`,
  components: (vehicleId: string) => request<Schemas['ComponentFootprint'][]>(`/vehicles/${vehicleId}/components`),
  pcfUrl: (vehicleId: string, component?: string) =>
    `${API_BASE}/export/pcf/${vehicleId}${component ? `?component=${encodeURIComponent(component)}` : ''}`,
  reviewQueue: (status: 'pending' | 'approved' | 'rejected' | 're_extract' | 'all' = 'pending') =>
    request<Schemas['ReviewItem'][]>(`/review/queue?status=${status}`),
  reviewDecide: (id: number, body: { decision: 'approve' | 'reject' | 're_extract'; pedigree?: Schemas['Pedigree']; note?: string }) =>
    request<Schemas['ReviewItem']>(`/review/${id}/decision`, { method: 'POST', body: JSON.stringify(body) }),
  reviewRuns: () => request<Schemas['ExtractionRun'][]>('/review/runs'),
  reviewReplay: (runId: string) =>
    request<{ run_id: string; log: string[]; summary: Schemas['ExtractionSummary'] }>(`/review/runs/${encodeURIComponent(runId)}/replay`),
  reviewReady: () =>
    request<{ entity: string; period: string; source_id: string; quantities: string[]; ready: boolean }[]>('/review/ready'),
  reviewContribute: (entity: string, period: string) =>
    request<Schemas['Submission']>('/review/contribute', { method: 'POST', body: JSON.stringify({ entity, period }) }),
  vaultAggregates: () => request<Schemas['VaultAggregate'][]>('/vault/aggregates'),
  vaultSubmit: (body: { contributor: string; product: string; product_unit: string; metric: string; value: number; year: number }) =>
    request<{ receipt: number; received_at: string }>('/vault/entries', { method: 'POST', body: JSON.stringify(body) }),
  vaultContribute: (key: string) =>
    request<Schemas['Submission']>('/vault/aggregates/contribute', { method: 'POST', body: JSON.stringify({ key }) }),
  insights: (body: CompareIn) =>
    request<Schemas['Insight'][]>('/insights', { method: 'POST', body: JSON.stringify(body) }),
}
