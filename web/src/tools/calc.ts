// The Calculator's calls to the engine, each one cancellable: the page hands over the AbortSignal from useLoad, so a
// calculation the person has moved away from (another vehicle, another year, Cancel) stops waiting and can never
// overwrite a newer answer. Every call is the client's own (api/client.ts api.*), which takes the signal.
//
// Busy engine (A-DEP-01: about 120 calculations a minute per address; A-DEP-10: two at once): when the API answers 429 it says how many
// seconds to wait (retry_after). A calculation then waits that long, quietly, and asks again; a page that needs many
// small calculations (Scenarios) also keeps only a few in flight at once (`pool`). Waiting longer than a minute is
// not done silently: the 429 reaches the page, which says so in plain words.
import { api, ApiError, type AssessIn, type CompareIn } from '../api/client'

type Opts = { signal?: AbortSignal; retries?: number }

/** Resolves after `ms`, or rejects at once with an AbortError when the signal fires. */
export function pause(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(new DOMException('Aborted', 'AbortError')); return }
    const t = setTimeout(() => { signal?.removeEventListener('abort', stop); resolve() }, ms)
    const stop = () => { clearTimeout(t); reject(new DOMException('Aborted', 'AbortError')) }
    signal?.addEventListener('abort', stop, { once: true })
  })
}

/** Seconds the API asked us to wait, from a 429 answer (body retry_after), or null. */
export function retryAfter(e: unknown): number | null {
  if (!(e instanceof ApiError) || e.status !== 429) return null
  const b = e.body as { retry_after?: unknown } | undefined
  const s = typeof b?.retry_after === 'number' ? b.retry_after : Number.NaN
  return Number.isFinite(s) && s > 0 ? s : 5
}

/** Run one call; on 429 wait as asked (up to a minute) and try again, `retries` times (default once). */
async function retrying<T>(call: (signal?: AbortSignal) => Promise<T>, { signal, retries = 1 }: Opts = {}): Promise<T> {
  for (let left = retries; ; left--) {
    try {
      return await call(signal)
    } catch (e) {
      const wait = retryAfter(e)
      if (wait === null || left <= 0 || wait > 60) throw e
      await pause(wait * 1000, signal)
    }
  }
}

export type MapIn = Parameters<typeof api.map>[0]
export type BatteryIn = Parameters<typeof api.battery>[0]
export type CaseId = 'CS-A' | 'e-3W'

/** The client's own calls (api/client.ts), with the wait-and-retry above. */
export const calc = {
  vehicles: (caseId: CaseId | 'all', o?: Opts) => retrying((s) => api.vehicles(caseId, s), o),
  states: (o?: Opts) => retrying((s) => api.states(s), o),
  assess: (body: AssessIn, o?: Opts) => retrying((s) => api.assess(body, s), o),
  compare: (body: CompareIn, o?: Opts) => retrying((s) => api.compare(body, s), o),
  insights: (body: CompareIn, o?: Opts) => retrying((s) => api.insights(body, s), o),
  map: (body: MapIn, o?: Opts) => retrying((s) => api.map(body, s), o),
  battery: (body: BatteryIn, o?: Opts) => retrying((s) => api.battery(body, s), o),
  gaps: (caseStudy: 'CS-A' | 'CS-B', top: number, o?: Opts) => retrying((s) => api.qualityGaps({ case_study: caseStudy, top }, s), o),
  components: (vehicleId: string, o?: Opts) => retrying((s) => api.components(vehicleId, s), o),
  vehicle: (vehicleId: string, o?: Opts) => retrying((s) => api.vehicle(vehicleId, s), o),
  materials: (o?: Opts) => retrying((s) => api.materials(s), o),
  processes: (q: string, source: string | null, o?: Opts) => retrying((s) => api.processes(q, source ?? undefined, s), o),
}

/** Run `jobs` with at most `size` in flight at once; `onDone` counts finished jobs (for "12 of 30 done"). Stops at
 *  the first failure: no further job starts (the ones already in flight finish or are cancelled by the caller's
 *  signal), so a refused page does not keep spending the visitor's calculation budget. */
export async function pool<T>(jobs: (() => Promise<T>)[], size: number, onDone?: (n: number) => void): Promise<T[]> {
  const out: T[] = new Array(jobs.length)
  let next = 0, done = 0, failed = false
  const worker = async () => {
    while (!failed && next < jobs.length) {
      const i = next++
      try {
        out[i] = await jobs[i]()
      } catch (e) {
        failed = true
        throw e
      }
      onDone?.(++done)
    }
  }
  await Promise.all(Array.from({ length: Math.min(size, jobs.length) }, worker))
  return out
}
