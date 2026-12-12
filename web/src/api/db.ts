// Database explorer client (/db routes, api/dbexplorer.py). Types come from the contract (schema.d.ts).
import { API_BASE, request, send, type Schemas } from './client'

export type DbInfo = Schemas['DbInfo']
export type DbTableSummary = Schemas['DbTableSummary']
export type DbTable = Schemas['DbTable']
export type DbColumn = Schemas['DbColumn']
export type DbRows = Schemas['DbRows']
export type DbRow = DbRows['rows'][number]
export type DbRecord = Schemas['DbRecord']
export type DbProfile = Schemas['DbProfile']
export type DbActivity = Schemas['DbActivity']
export type DbAuditEntry = Schemas['DbAuditEntry']
export type DbSearch = Schemas['DbSearch']
export type DbSearchGroup = DbSearch['groups'][number]

export type DbRelation = Schemas['DbRelation']
export type DbSchemaMap = { tables: DbTable[]; relations: DbRelation[] }
export type DbStats = Schemas['DbStats']
export type DbGraph = Schemas['DbGraph']
export type DbQueryExample = Schemas['DbQueryExample']
export type DbQueryResult = Schemas['DbQueryResult']
export type DbQueryError = Schemas['DbQueryError']
export type QueryOutcome = { ok: true; result: DbQueryResult } | { ok: false; status: number; error: DbQueryError }

export type StatsQuery = {
  table: string
  group_by: string[]
  measure?: 'count' | 'count_distinct' | 'sum' | 'avg' | 'min' | 'max'
  column?: string
  bucket?: 'day' | 'week' | 'month' | 'quarter' | 'year'
  q?: string
  filters?: string[]
  order?: 'value' | 'key'
  limit?: number
}

export type ActivityQuery = { limit?: number; offset?: number; actor?: string; action?: string; object_type?: string; object_id?: string }

export type RowsQuery = {
  limit?: number
  offset?: number
  sort?: string
  q?: string
  filters?: string[]
  columns?: string[]
}

function rowsParams(q: RowsQuery): URLSearchParams {
  const p = new URLSearchParams()
  if (q.limit !== undefined) p.set('limit', String(q.limit))
  if (q.offset) p.set('offset', String(q.offset))
  if (q.sort) p.set('sort', q.sort)
  if (q.q) p.set('q', q.q)
  for (const f of q.filters ?? []) p.append('filter', f)
  if (q.columns?.length) p.set('columns', q.columns.join(','))
  return p
}

const enc = encodeURIComponent

/** The read calls take an optional AbortSignal last (useLoad's), so an abandoned request is really cancelled. */
export const db = {
  info: (signal?: AbortSignal) => request<DbInfo>('/db/info', { signal }),
  tables: (signal?: AbortSignal) => request<DbTableSummary[]>('/db/tables', { signal }),
  table: (name: string, signal?: AbortSignal) => request<DbTable>(`/db/tables/${enc(name)}`, { signal }),
  rows: (table: string, q: RowsQuery, signal?: AbortSignal) => request<DbRows>(`/db/tables/${enc(table)}/rows?${rowsParams(q)}`, { signal }),
  /** Link that downloads the whole filtered view (not only the page on screen). */
  exportUrl: (table: string, q: RowsQuery, format: 'csv' | 'json') => {
    const p = rowsParams({ ...q, limit: undefined, offset: undefined })
    if (format === 'csv') p.set('format', 'csv')
    else p.set('download', 'true')
    return `${API_BASE}/db/tables/${enc(table)}/rows?${p}`
  },
  record: (table: string, pk: string, signal?: AbortSignal) => request<DbRecord>(`/db/tables/${enc(table)}/rows/${enc(pk)}`, { signal }),
  profile: (table: string, signal?: AbortSignal) => request<DbProfile>(`/db/tables/${enc(table)}/profile`, { signal }),
  activity: (q: ActivityQuery = {}, signal?: AbortSignal) =>
    request<DbActivity>(`/db/activity?${new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined && v !== '').map(([k, v]) => [k, String(v)]))}`, { signal }),
  schema: (signal?: AbortSignal) => request<DbSchemaMap>('/db/schema', { signal }),
  /** Grouped counts and sums for charts. */
  stats: (q: StatsQuery, signal?: AbortSignal) => {
    const p = new URLSearchParams({ table: q.table, group_by: q.group_by.join(',') })
    if (q.measure) p.set('measure', q.measure)
    if (q.column) p.set('column', q.column)
    if (q.bucket) p.set('bucket', q.bucket)
    if (q.q) p.set('q', q.q)
    for (const f of q.filters ?? []) p.append('filter', f)
    if (q.order) p.set('order', q.order)
    if (q.limit) p.set('limit', String(q.limit))
    return request<DbStats>(`/db/stats?${p}`, { signal })
  },
  graph: (table: string, pk: string, depth = 1, fanout = 20, signal?: AbortSignal) =>
    request<DbGraph>(`/db/graph?${new URLSearchParams({ table, pk, depth: String(depth), fanout: String(fanout) })}`, { signal }),
  examples: (signal?: AbortSignal) => request<DbQueryExample[]>('/db/query/examples', { signal }),
  /** Run one read-only query. A refused or failed query is an outcome, not an exception: its message, hint and
   *  position are shown next to the editor. Only a network failure or an unreadable answer throws. */
  query: async (sql: string, limit: number, signal?: AbortSignal): Promise<QueryOutcome> => {
    const res = await send('/db/query', { method: 'POST', json: { sql, limit }, signal })
    if (res.ok) return { ok: true, result: (await res.json()) as DbQueryResult }
    const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
    const detail = typeof body?.detail === 'string' ? body.detail : res.status === 422 ? 'The query could not be read.' : res.statusText || `Request failed (${res.status})`
    return { ok: false, status: res.status, error: { ...(body as object), detail } as DbQueryError }
  },
  /** Every table at once, best matches first within each table. */
  search: (q: string, opts: { tables?: string[]; limit?: number } = {}, signal?: AbortSignal) => {
    const p = new URLSearchParams({ q })
    if (opts.tables?.length) p.set('tables', opts.tables.join(','))
    if (opts.limit) p.set('limit', String(opts.limit))
    return request<DbSearch>(`/db/search?${p}`, { signal })
  },
}

/** In-app address of a record. */
export const recordPath = (table: string, pk: string) => `/db/t/${enc(table)}/${enc(pk)}`
export const tablePath = (table: string) => `/db/t/${enc(table)}`
export const searchPath = (q: string) => `/db/search?${new URLSearchParams({ q })}`
/** Address of a table view narrowed by filters (column:op:value) and/or a search. */
export const filteredPath = (table: string, filters: string[], q?: string) => {
  const p = new URLSearchParams()
  for (const f of filters) p.append('filter', f)
  if (q) p.set('q', q)
  const qs = p.toString()
  return qs ? `${tablePath(table)}?${qs}` : tablePath(table)
}
