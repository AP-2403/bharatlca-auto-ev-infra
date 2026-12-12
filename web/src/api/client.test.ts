// request(): the shared fetch wrapper every screen uses. Runs in plain Node with fetch replaced (src/test/mockApi.ts).
import { describe, expect, it, vi } from 'vitest'
import { callsTo, mockApi } from '../test/mockApi'
import { API_BASE, ApiError, api, request } from './client'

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
