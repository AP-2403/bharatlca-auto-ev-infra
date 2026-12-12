// request(): the shared fetch wrapper every screen uses. Runs in plain Node with fetch replaced (src/test/mockApi.ts).
import { describe, expect, it, vi } from 'vitest'
import { callsTo, mockApi } from '../test/mockApi'
import { API_BASE, ApiError, api, onSessionEnded, request, SUBMISSIONS_PAGE } from './client'

describe('request', () => {
  it('goes to the API base and returns the parsed body', async () => {
    const f = mockApi({ 'GET /health': { status: 'ok' } })
    await expect(request('/health')).resolves.toEqual({ status: 'ok' })
    expect(API_BASE).toBe('http://api.test') // vitest.config.ts sets VITE_API_BASE
    expect(f).toHaveBeenCalledOnce()
    expect(f.mock.calls[0][0]).toBe('http://api.test/health')
  })

  it("sends the session cookie (credentials: 'include') and a JSON content type", async () => {
    const f = mockApi({ 'GET /health': { status: 'ok' } })
    await request('/health')
    const init = f.mock.calls[0][1]!
    expect(init.credentials).toBe('include')
    expect(init.headers).toEqual({ 'Content-Type': 'application/json' })
  })

  it('keeps the caller method and body, and still sends the cookie', async () => {
    const f = mockApi({ 'POST /provenance/signoff': { values_approved: 3 } })
    await api.signoff({ source_id: 'S-1', note: 'ok' })
    const [call] = callsTo(f, 'POST /provenance/signoff')
    expect(call.init?.method).toBe('POST')
    expect(call.init?.credentials).toBe('include')
    expect(call.body).toEqual({ source_id: 'S-1', note: 'ok' })
  })

  it('turns a non-2xx answer into an ApiError carrying the status and the detail', async () => {
    mockApi({ 'GET /vehicles/x': { status: 404, body: { detail: 'No vehicle x' } } })
    const err = await request('/vehicles/x').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toBeInstanceOf(Error)
    expect((err as ApiError).status).toBe(404)
    expect((err as ApiError).message).toBe('No vehicle x')
  })

  it('uses the status text when the error body is not JSON or has no detail', async () => {
    vi.stubGlobal('fetch', () => Promise.resolve(new Response('<html>bad gateway</html>', { status: 502, statusText: 'Bad Gateway' })))
    await expect(request('/health')).rejects.toMatchObject({ status: 502, message: 'Bad Gateway' })

    mockApi({ 'GET /health': { status: 403, body: { error: 'x' } } })
    const err = (await request('/health').catch((e: unknown) => e)) as ApiError
    expect(err.status).toBe(403)
    expect(typeof err.message).toBe('string')
  })

  it('rejects with the network error itself when the API cannot be reached (not an ApiError)', async () => {
    mockApi({ 'GET /health': { network: true } })
    const err = await request('/health').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(TypeError)
    expect(err).not.toBeInstanceOf(ApiError)
  })

  it('gives a readable message for a 422 whose detail is a list (FastAPI validation error)', async () => {
    mockApi({ 'POST /assess': { status: 422, body: { detail: [{ loc: ['body', 'vehicle_id'], msg: 'Field required', type: 'missing' }] } } })
    const err = (await request('/assess', { method: 'POST', body: '{}' }).catch((e: unknown) => e)) as ApiError
    expect(err.status).toBe(422)
    expect(err.message).not.toContain('[object Object]')
  })
})

describe('api helpers', () => {
  it('encode path segments and query values', async () => {
    const f = mockApi({ 'GET /vehicles/a%2Fb%20c': {}, 'GET /vehicles': [] })
    await api.vehicle('a/b c')
    await api.vehicles('e-3W')
    expect(f.mock.calls.map((c) => c[0])).toEqual(['http://api.test/vehicles/a%2Fb%20c', 'http://api.test/vehicles?case=e-3W'])
  })
})

describe('session ended (a 401 from a data call)', () => {
  it('is reported for a data call answered 401, by request(), the upload path and db.query', async () => {
    const { db } = await import('./db')
    const ended = vi.fn()
    const stop = onSessionEnded(ended)
    mockApi({
      'GET /db/tables': { status: 401, body: { detail: 'Sign in to see the data. A guest sign-in is enough to read.' } },
      'POST /contribute': { status: 401, body: { detail: 'Sign in' } },
      'POST /db/query': { status: 401, body: { detail: 'Sign in' } },
    })
    const err = await db.tables().catch((e: unknown) => e)
    expect((err as ApiError).status).toBe(401)
    expect((err as ApiError).message).toBe('Sign in to see the data. A guest sign-in is enough to read.')
    expect(ended).toHaveBeenCalledTimes(1)
    await api.contribute('process', new File(['x'], 'p.xlsx')).catch(() => {})
    expect(ended).toHaveBeenCalledTimes(2)
    const out = await db.query('select 1', 10)
    expect(out.ok).toBe(false)
    expect(ended).toHaveBeenCalledTimes(3)
    stop()
  })

  it('is not reported for a 401 from /auth/* (a wrong password is part of signing in)', async () => {
    const ended = vi.fn()
    const stop = onSessionEnded(ended)
    mockApi({ 'POST /auth/login': { status: 401, body: { detail: 'Wrong email or password.' } } })
    await request('/auth/login', { method: 'POST', body: '{}' }).catch(() => {})
    expect(ended).not.toHaveBeenCalled()
    stop()
  })

  it('is not reported for other failures (403, 404) or after the listener stops', async () => {
    const ended = vi.fn()
    const stop = onSessionEnded(ended)
    mockApi({ 'POST /releases': { status: 403, body: { detail: 'Admins only' } }, 'GET /vehicles/x': { status: 404, body: {} }, 'GET /db/info': { status: 401, body: {} } })
    await api.release({}).catch(() => {})
    await request('/vehicles/x').catch(() => {})
    expect(ended).not.toHaveBeenCalled()
    stop()
    await request('/db/info').catch(() => {})
    expect(ended).not.toHaveBeenCalled()
  })

  it('asks only GET /showcase for the public landing data', async () => {
    const f = mockApi({ 'GET /showcase': { tables: [], sources: [], preview: null, trace: null } })
    await expect(api.showcase()).resolves.toEqual({ tables: [], sources: [], preview: null, trace: null })
    expect(f.mock.calls[0][0]).toBe('http://api.test/showcase')
  })
})

describe('api.submissions', () => {
  it('asks page after page until it has every submission, not just the newest page', async () => {
    const page = (from: number, n: number) => Array.from({ length: n }, (_, i) => ({ id: from + i }))
    const f = mockApi({
      'GET /contribute': () => {
        const offset = Number(new URL(String(f.mock.calls.at(-1)![0])).searchParams.get('offset'))
        return offset === 0 ? page(0, SUBMISSIONS_PAGE) : page(SUBMISSIONS_PAGE, 3)
      },
    })
    const all = await api.submissions()
    expect(all).toHaveLength(SUBMISSIONS_PAGE + 3)
    const urls = callsTo(f, 'GET /contribute').map((c) => new URL(c.url).searchParams)
    expect(urls.map((u) => [u.get('limit'), u.get('offset')])).toEqual([[String(SUBMISSIONS_PAGE), '0'], [String(SUBMISSIONS_PAGE), String(SUBMISSIONS_PAGE)]])
  })

  it('stops after one call when the first page is not full, and keeps the status filter', async () => {
    const f = mockApi({ 'GET /contribute': [{ id: 1 }] })
    await expect(api.submissions('approved')).resolves.toEqual([{ id: 1 }])
    const [call] = callsTo(f, 'GET /contribute')
    expect(new URL(call.url).searchParams.get('status')).toBe('approved')
    expect(callsTo(f, 'GET /contribute')).toHaveLength(1)
  })
})
