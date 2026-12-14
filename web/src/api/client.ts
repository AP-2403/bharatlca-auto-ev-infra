// Typed API client and the one transport every call uses (send, request). Types are generated from the contract:
//   npm run api:types   (contracts/api/openapi.yaml -> src/api/schema.d.ts)
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type Distribution = Schemas['Distribution']
export type DQBadge = Schemas['DQBadge']
export type Scenario = Schemas['Scenario']
// Request-side scenario: the contract gives every field but state and purchase_year a server default.
export type ScenarioIn = Pick<Scenario, 'state' | 'purchase_year'> & Partial<Scenario>
/** One change of a build-your-own vehicle: the total mass of one material in one component (0 removes it). */
export type BomOverride = NonNullable<Schemas['AssessRequest']['bom_overrides']>[number]
export type AssessIn = { vehicle_id: string; scenario: ScenarioIn; bom_overrides?: BomOverride[]; uncertainty?: boolean; n_runs?: number }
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

/** A 4xx or 5xx answer. `message` is the API's sentence (`detail`), or the status text when it sent none. The rest
 *  comes from the error envelope (docs/api_conventions.md): a snake_case `code`, the `requestId` to quote when
 *  asking for help, `fields` for a 422, and the whole body for routes that add their own extras. */
export class ApiError extends Error {
  status: number
  code?: string
  requestId?: string
  fields?: { path: string; message: string }[]
  body?: unknown
  constructor(status: number, message: string, body?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    if (body && typeof body === 'object') {
      const b = body as Record<string, unknown>
      this.body = body
      if (typeof b.code === 'string') this.code = b.code
      if (typeof b.request_id === 'string') this.requestId = b.request_id
      if (Array.isArray(b.fields)) {
        this.fields = b.fields.flatMap((f) => (f && typeof f === 'object' && 'message' in f
          ? [{ path: String((f as { path?: unknown }).path ?? ''), message: String((f as { message: unknown }).message) }] : []))
      }
    }
  }
}

/** `detail` is a sentence; an older answer may still carry FastAPI's list of {loc, msg}: either becomes one line. */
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

/** Reports a 401 from any path outside /auth/ (send() calls it for every request). */
export function noteStatus(path: string, status: number): void {
  if (status === 401 && !path.startsWith('/auth/')) sessionEvents.dispatchEvent(new Event(ENDED))
}

// ---------------------------------------------------------------- the one transport
/** What a request may carry besides fetch's own options: `json` (sent as a JSON body) or `form` (multipart; the
 *  browser sets the boundary). `signal` cancels it (hooks/useLoad.ts passes one). */
export type RequestOptions = Omit<RequestInit, 'body'> & { body?: BodyInit | null; json?: unknown; form?: FormData }

/** Every call to the API goes through here: the address, the session cookie (credentials), the content type and
 *  the 401 report are decided once. Returns the raw answer; most callers want request(). */
export async function send(path: string, opts: RequestOptions = {}): Promise<Response> {
  const { json, form, body, headers, ...rest } = opts
  const res = await fetch(`${API_BASE}${path}`, {
    // no content type for a form: the browser writes it with the multipart boundary
    headers: form ? headers : { 'Content-Type': 'application/json', ...(headers as Record<string, string> | undefined) },
    credentials: 'include',
    ...rest,
    ...(form ? { body: form } : json !== undefined ? { body: JSON.stringify(json) } : body !== undefined ? { body } : {}),
  })
  noteStatus(path, res.status)
  return res
}

/** The ApiError for a failed answer: the API's sentence when it sent one, else the status text. */
export async function errorOf(res: Response): Promise<ApiError> {
  const body: unknown = await res.json().catch(() => null)
  const detail = body && typeof body === 'object' ? detailText((body as { detail?: unknown }).detail) : null
  return new ApiError(res.status, detail ?? (res.statusText || `Request failed (${res.status})`), body)
}

/** Call the API and return the parsed JSON body (undefined for an empty answer, such as 204). A 4xx or 5xx throws
 *  an ApiError; no answer at all (network down, API restarting) throws the browser's own error; a cancelled
 *  request throws an AbortError (lib/errors.ts isAbort). */
export async function request<T>(path: string, opts?: RequestOptions): Promise<T> {
  const res = await send(path, opts)
  if (!res.ok) throw await errorOf(res)
  if (res.status === 204) return undefined as T
  const text = await res.text()
  return (text ? JSON.parse(text) : undefined) as T
}

/** Submissions per answer when asking for all of them (the API's most; it answers 500 unless asked). */
export const SUBMISSIONS_PAGE = 1000

/** Every submission the viewer may see, newest first. GET /contribute answers one page at a time (the X-Total-Count
 *  header says how many match), so this asks page after page until it has them all: the screens count and publish
 *  from the whole list, never from its newest part alone. */
async function allSubmissions(status?: string, signal?: AbortSignal): Promise<Schemas['Submission'][]> {
  const out: Schemas['Submission'][] = []
  for (let offset = 0; ; offset += SUBMISSIONS_PAGE) {
    const q = new URLSearchParams({ limit: String(SUBMISSIONS_PAGE), offset: String(offset) })
    if (status) q.set('status', status)
    const res = await send(`/contribute?${q}`, { signal })
    if (!res.ok) throw await errorOf(res)
    const rows = (await res.json()) as Schemas['Submission'][]
    out.push(...rows)
    const total = Number(res.headers.get('X-Total-Count'))
    if (rows.length < SUBMISSIONS_PAGE || (total > 0 && out.length >= total)) return out
  }
}

/** A filled template file and its kind, as a multipart form. */
function upload<T>(path: string, kind: TemplateKind, file: File): Promise<T> {
  const form = new FormData()
  form.append('kind', kind)
  form.append('file', file)
  return request<T>(path, { method: 'POST', form })
}

/** Every call takes an optional AbortSignal last (useLoad's), so a request the person has moved away from is
 *  really cancelled. */
export const api = {
  health: (signal?: AbortSignal) => request<{ status: string }>('/health', { signal }),
  states: (signal?: AbortSignal) => request<Schemas['State'][]>('/states', { signal }),
  vehicles: (caseId: 'CS-A' | 'e-3W' | 'all' = 'CS-A', signal?: AbortSignal) =>
    request<Schemas['VehicleSummary'][]>(`/vehicles?case=${encodeURIComponent(caseId)}`, { signal }),
  vehicle: (id: string, signal?: AbortSignal) => request<Schemas['Vehicle']>(`/vehicles/${encodeURIComponent(id)}`, { signal }),
  materials: (signal?: AbortSignal) => request<Schemas['Material'][]>('/materials', { signal }),
  gridFactors: (q: { state?: string; year_from?: number; year_to?: number; scenario?: string; basis?: string }, signal?: AbortSignal) =>
    request<Schemas['GridFactor'][]>(
      `/grid/factors?${new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]))}`, { signal },
    ),
  qualitySummary: (signal?: AbortSignal) => request<QualitySummary>('/quality/summary', { signal }),
  qualityGaps: (q: { case_study?: 'CS-A' | 'CS-B'; top?: number } = {}, signal?: AbortSignal) =>
    request<Schemas['DataGap'][]>(`/quality/gaps?${new URLSearchParams(Object.entries(q).map(([k, v]) => [k, String(v)]))}`, { signal }),
  processes: (q: string, source?: string, signal?: AbortSignal) =>
    request<Schemas['ProcessSummary'][]>(`/provenance/processes?q=${encodeURIComponent(q)}${source ? `&source=${encodeURIComponent(source)}` : ''}&limit=200`, { signal }),
  process: (id: string, signal?: AbortSignal) => request<Schemas['ProcessDetail']>(`/provenance/process/${encodeURIComponent(id)}`, { signal }),
  signoffStatus: (signal?: AbortSignal) => request<paths['/provenance/signoff']['get']['responses']['200']['content']['application/json']>('/provenance/signoff', { signal }),
  // write routes record the signed-in admin (A-C-03): no name goes in the body
  signoff: (body: { source_id: string; note?: string | null }) =>
    request<{ values_approved: number; reviewer?: string }>('/provenance/signoff', { method: 'POST', body: JSON.stringify(body) }),
  trace: (exchangeId: number, signal?: AbortSignal) => request<Trace>(`/provenance/exchange/${exchangeId}`, { signal }),
  assess: (body: AssessIn, signal?: AbortSignal) =>
    request<Schemas['AssessResult']>('/assess', { method: 'POST', json: body, signal }),
  compare: (body: CompareIn, signal?: AbortSignal) =>
    request<Schemas['CompareResult']>('/compare', { method: 'POST', json: body, signal }),
  map: (body: { metric: 'grid_ef' | 'bev_minus_alt' | 'p_bev_lower'; year: number; alt_vehicle_id?: string;
    bev_vehicle_id?: string; scenario?: ScenarioIn }, signal?: AbortSignal) =>
    request<Schemas['MapResult']>('/map', { method: 'POST', json: body, signal }),
  battery: (body: Partial<Schemas['BatteryRequest']>, signal?: AbortSignal) =>
    request<Schemas['BatteryResult']>('/battery', { method: 'POST', json: body, signal }),
  submissions: (status?: string, signal?: AbortSignal) => allSubmissions(status, signal),
  submission: (id: number, signal?: AbortSignal) => request<Schemas['Submission']>(`/contribute/${id}`, { signal }),
  contribute: (kind: TemplateKind, file: File) => upload<Schemas['Submission']>('/contribute', kind, file),
  /** Steps 2-3 of a filled file without saving; the answer carries the payload read from it. */
  contributeCheckFile: (kind: TemplateKind, file: File) => upload<Schemas['ContributeCheck']>('/contribute/check', kind, file),
  /** Template of one submission (admins only: not yet public, A-DB-02). */
  submissionPayload: (id: number, signal?: AbortSignal) => request<Schemas['Submission']>(`/contribute/${id}/payload`, { signal }),
  contributeOptions: (signal?: AbortSignal) => request<Schemas['ContributeOptions']>('/contribute/options', { signal }),
  /** Steps 2-3 without saving anything. */
  contributeCheck: (kind: TemplateKind, payload: object) =>
    request<Schemas['ContributeCheck']>('/contribute/check', { method: 'POST', body: JSON.stringify({ kind, payload }) }),
  contributeJson: (kind: TemplateKind, payload: object) =>
    request<Schemas['Submission']>('/contribute/json', { method: 'POST', body: JSON.stringify({ kind, payload }) }),
  decide: (id: number, body: { decision: 'approve' | 'reject'; dq_score?: number | null; note?: string | null }) =>
    request<Schemas['Submission']>(`/contribute/${id}/decision`, { method: 'POST', body: JSON.stringify(body) }),
  releases: (signal?: AbortSignal) => request<Schemas['Release'][]>('/releases', { signal }),
  release: (body: { version?: string | null; notes?: string | null }) =>
    request<Schemas['Release']>('/releases', { method: 'POST', body: JSON.stringify(body) }),
  templateUrl: (kind: string) => `${API_BASE}/templates/${kind}`,
  release_: (signal?: AbortSignal) => request<Schemas['Release']>('/meta/release', { signal }),
  sources: (signal?: AbortSignal) => request<SourceItem[]>('/sources', { signal }),
  /** Public: what the landing page shows, without a sign-in. */
  showcase: (signal?: AbortSignal) => request<Showcase>('/showcase', { signal }),
  url: (path: string) => `${API_BASE}${path}`,
  components: (vehicleId: string, signal?: AbortSignal) => request<Schemas['ComponentFootprint'][]>(`/vehicles/${encodeURIComponent(vehicleId)}/components`, { signal }),
  pcfUrl: (vehicleId: string, component?: string) =>
    `${API_BASE}/export/pcf/${vehicleId}${component ? `?component=${encodeURIComponent(component)}` : ''}`,
  reviewQueue: (status: 'pending' | 'approved' | 'rejected' | 're_extract' | 'all' = 'pending', signal?: AbortSignal) =>
    request<Schemas['ReviewItem'][]>(`/review/queue?status=${status}`, { signal }),
  reviewDecide: (id: number, body: { decision: 'approve' | 'reject' | 're_extract'; pedigree?: Schemas['Pedigree']; note?: string }) =>
    request<Schemas['ReviewItem']>(`/review/${id}/decision`, { method: 'POST', body: JSON.stringify(body) }),
  /** Suggested scores, decision, note and explanation by written rules; no ids: every waiting value. */
  reviewAssist: (ids: number[], signal?: AbortSignal) =>
    request<{ assistant: boolean; items: Schemas['ReviewAssist'][] }>('/review/assist', { method: 'POST', body: JSON.stringify({ ids }), signal }),
  reviewAssistApprove: (ids: number[]) =>
    request<{ approved: number[]; held: { id: number; why: string }[] }>('/review/assist/approve', { method: 'POST', body: JSON.stringify({ ids }) }),
  /** One decision for the chosen values, applied only where the rules suggest that same decision. */
  reviewAssistDecide: (ids: number[], decision: 'approve' | 'reject' | 're_extract') =>
    request<{ decision: string; decided: number[]; held: { id: number; why: string }[] }>('/review/assist/decide', { method: 'POST', body: JSON.stringify({ ids, decision }) }),
  reviewQuestions: (id: number, signal?: AbortSignal) => request<Schemas['ReviewAnswer'][]>(`/review/${id}/questions`, { signal }),
  reviewAsk: (id: number, question: string) =>
    request<Schemas['ReviewAnswer']>(`/review/${id}/ask`, { method: 'POST', body: JSON.stringify({ question }) }),
  reviewRuns: (signal?: AbortSignal) => request<Schemas['ExtractionRun'][]>('/review/runs', { signal }),
  reviewReplay: (runId: string, signal?: AbortSignal) =>
    request<{ run_id: string; log: string[]; summary: Schemas['ExtractionSummary'] }>(`/review/runs/${encodeURIComponent(runId)}/replay`, { signal }),
  reviewReady: (signal?: AbortSignal) =>
    request<{ entity: string; period: string; source_id: string; quantities: string[]; ready: boolean; submission: number | null; conflict: boolean }[]>('/review/ready', { signal }),
  reviewContribute: (entity: string, period: string, sourceId?: string) =>
    request<Schemas['Submission']>('/review/contribute', { method: 'POST', body: JSON.stringify(sourceId ? { entity, period, source_id: sourceId } : { entity, period }) }),
  vaultAggregates: (signal?: AbortSignal) => request<Schemas['VaultAggregate'][]>('/vault/aggregates', { signal }),
  vaultSubmit: (body: { contributor: string; product: string; product_unit: string; metric: string; value: number; year: number }) =>
    request<{ receipt: number; received_at: string }>('/vault/entries', { method: 'POST', body: JSON.stringify(body) }),
  vaultContribute: (key: string) =>
    request<Schemas['Submission']>('/vault/aggregates/contribute', { method: 'POST', body: JSON.stringify({ key }) }),
  insights: (body: CompareIn, signal?: AbortSignal) =>
    request<Schemas['Insight'][]>('/insights', { method: 'POST', json: body, signal }),
}
