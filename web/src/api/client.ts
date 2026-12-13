// Typed API client. Types are generated from the frozen contract:
//   npm run api:types   (contracts/api/openapi.yaml -> src/api/schema.d.ts)
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type Distribution = Schemas['Distribution']
export type DQBadge = Schemas['DQBadge']
export type Scenario = Schemas['Scenario']
// Request-side scenario: the contract gives every field but state and purchase_year a server default.
export type ScenarioIn = Pick<Scenario, 'state' | 'purchase_year'> & Partial<Scenario>
export type BomOverride = { component: string; material: string; mass_kg: number }
export type AssessIn = { vehicle_id: string; scenario: ScenarioIn; uncertainty?: boolean; n_runs?: number; bom_overrides?: BomOverride[] }
export type CompareIn = {
  alternatives: { label: string; vehicle_id: string; scenario: ScenarioIn }[]
  grid_scenarios?: Schemas['GridScenario'][]
  n_runs?: number
  seed?: number
}
export type QualitySummary = Schemas['QualitySummary']
export type Trace = Schemas['Trace']

export const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }))
    throw new ApiError(res.status, body.detail ?? res.statusText)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<{ status: string }>('/health'),
  states: () => request<Schemas['State'][]>('/states'),
  vehicles: (caseId: 'CS-A' | 'e-3W' | 'all' = 'CS-A') =>
    request<Schemas['VehicleSummary'][]>(`/vehicles?case=${encodeURIComponent(caseId)}`),
  vehicle: (id: string) => request<Schemas['Vehicle']>(`/vehicles/${encodeURIComponent(id)}`),
  materials: () => request<Schemas['Material'][]>('/materials'),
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
  signoff: (body: { source_id: string; reviewer: string; note?: string | null }) =>
    request<{ values_approved: number }>('/provenance/signoff', { method: 'POST', body: JSON.stringify(body) }),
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
  contribute: async (kind: 'process' | 'bom' | 'grid', submitter: string, file: File) => {
    const fd = new FormData()
    fd.append('kind', kind)
    fd.append('submitter', submitter)
    fd.append('file', file)
    const res = await fetch(`${API_BASE}/contribute`, { method: 'POST', body: fd })
    if (!res.ok) {
      const body = await res.json().catch(() => ({ detail: res.statusText }))
      throw new ApiError(res.status, body.detail ?? res.statusText)
    }
    return res.json() as Promise<Schemas['Submission']>
  },
  decide: (id: number, body: { decision: 'approve' | 'reject'; reviewer: string; dq_score?: number | null; note?: string | null }) =>
    request<Schemas['Submission']>(`/contribute/${id}/decision`, { method: 'POST', body: JSON.stringify(body) }),
  releases: () => request<Schemas['Release'][]>('/releases'),
  release: (body: { actor: string; version?: string | null; notes?: string | null }) =>
    request<Schemas['Release']>('/releases', { method: 'POST', body: JSON.stringify(body) }),
  templateUrl: (kind: string) => `${API_BASE}/templates/${kind}`,
  release_: () => request<Schemas['Release']>('/meta/release'),
  sources: () => request<{ id: string; title: string; publisher?: string; layer?: string; tier: number; licence: string; url?: string; status: string }[]>('/sources'),
  url: (path: string) => `${API_BASE}${path}`,
  components: (vehicleId: string) => request<Schemas['ComponentFootprint'][]>(`/vehicles/${vehicleId}/components`),
  pcfUrl: (vehicleId: string, component?: string) =>
    `${API_BASE}/export/pcf/${vehicleId}${component ? `?component=${encodeURIComponent(component)}` : ''}`,
  reviewQueue: (status: 'pending' | 'approved' | 'rejected' | 're_extract' | 'all' = 'pending') =>
    request<Schemas['ReviewItem'][]>(`/review/queue?status=${status}`),
  reviewDecide: (id: number, body: { decision: 'approve' | 'reject' | 're_extract'; reviewer: string; pedigree?: Schemas['Pedigree']; note?: string }) =>
    request<Schemas['ReviewItem']>(`/review/${id}/decision`, { method: 'POST', body: JSON.stringify(body) }),
  reviewRuns: () => request<Schemas['ExtractionRun'][]>('/review/runs'),
  reviewReplay: (runId: string) =>
    request<{ run_id: string; log: string[]; summary: Schemas['ExtractionSummary'] }>(`/review/runs/${encodeURIComponent(runId)}/replay`),
  reviewReady: () =>
    request<{ entity: string; period: string; source_id: string; quantities: string[]; ready: boolean }[]>('/review/ready'),
  reviewContribute: (entity: string, period: string, submitter: string) =>
    request<Schemas['Submission']>('/review/contribute', { method: 'POST', body: JSON.stringify({ entity, period, submitter }) }),
  vaultAggregates: () => request<Schemas['VaultAggregate'][]>('/vault/aggregates'),
  vaultSubmit: (body: { contributor: string; product: string; product_unit: string; metric: string; value: number; year: number }) =>
    request<{ receipt: number; received_at: string }>('/vault/entries', { method: 'POST', body: JSON.stringify(body) }),
  vaultContribute: (key: string, submitter: string) =>
    request<Schemas['Submission']>('/vault/aggregates/contribute', { method: 'POST', body: JSON.stringify({ key, submitter }) }),
  insights: (body: CompareIn) =>
    request<Schemas['Insight'][]>('/insights', { method: 'POST', body: JSON.stringify(body) }),
}
