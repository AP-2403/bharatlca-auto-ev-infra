// Typed API client. Types are generated from the frozen contract:
//   npm run api:types   (contracts/api/openapi.yaml -> src/api/schema.d.ts)
import type { components } from './schema'

export type Schemas = components['schemas']
export type Distribution = Schemas['Distribution']
export type DQBadge = Schemas['DQBadge']
export type Scenario = Schemas['Scenario']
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
  qualitySummary: () => request<QualitySummary>('/quality/summary'),
  trace: (exchangeId: number) => request<Trace>(`/provenance/exchange/${exchangeId}`),
  assess: (body: Schemas['AssessRequest']) =>
    request<Schemas['AssessResult']>('/assess', { method: 'POST', body: JSON.stringify(body) }),
  compare: (body: Schemas['CompareRequest']) =>
    request<Schemas['CompareResult']>('/compare', { method: 'POST', body: JSON.stringify(body) }),
}
