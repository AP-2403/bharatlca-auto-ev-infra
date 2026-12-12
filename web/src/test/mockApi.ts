// A stand-in for the API in tests: replaces fetch with a function that answers "METHOD /path" from a table.
// Anything not in the table fails the test loudly, so a screen cannot quietly call a route nobody expected.
import { vi } from 'vitest'

/** An answer: a JSON body (status 200), an explicit status and body, a thrown network error, or a promise that
 *  never settles (to hold a screen in its loading state). */
export type Answer = unknown | { status: number; body?: unknown } | { network: true } | { pending: true }
export type Routes = Record<string, Answer | ((init: RequestInit | undefined) => Answer)>

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null

export function mockApi(routes: Routes) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input))
    const key = `${(init?.method ?? 'GET').toUpperCase()} ${url.pathname}`
    if (!(key in routes)) throw new Error(`unexpected request in test: ${key}`)
    const entry = routes[key]
    const a: Answer = typeof entry === 'function' ? (entry as (i: RequestInit | undefined) => Answer)(init) : entry
    if (isObj(a) && a.pending === true) return new Promise<Response>(() => {})
    if (isObj(a) && a.network === true) throw new TypeError('Failed to fetch')
    const [status, body] = isObj(a) && typeof a.status === 'number' && Object.keys(a).every((k) => k === 'status' || k === 'body')
      ? [a.status, a.body] : [200, a]
    return new Response(body === undefined ? null : JSON.stringify(body), {
      status, headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** The calls made to one "METHOD /path", with their parsed JSON bodies. */
export function callsTo(fetchMock: ReturnType<typeof mockApi>, key: string) {
  return fetchMock.mock.calls
    .filter(([input, init]) => `${(init?.method ?? 'GET').toUpperCase()} ${new URL(String(input)).pathname}` === key)
    .map(([input, init]) => ({ url: String(input), init, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined }))
}

export const CONFIG = { google_client_id: null, guest: true, sign_up: true, password_min: 8, read_only: false }

export const USERS = {
  guest: { id: null, email: null, name: 'Guest', role: 'guest', provider: 'guest', can_write: false, can_approve: false, prefs: {} },
  user: { id: 2, email: 'reader@example.org', name: 'Riya Reader', role: 'user', provider: 'password', can_write: false, can_approve: false, prefs: {} },
  editor: { id: 3, email: 'editor@example.org', name: 'Esha Editor', role: 'editor', provider: 'password', can_write: true, can_approve: false, prefs: {} },
  admin: { id: 1, email: 'admin@example.org', name: 'Asha Admin', role: 'admin', provider: 'password', can_write: true, can_approve: true, prefs: {} },
} as const
