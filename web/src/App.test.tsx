// @vitest-environment jsdom
// Route audit: no page that shows data opens without a sign-in, whatever address is typed in. A signed-out visitor
// lands on /login with the address they asked for as ?next=, and nothing but the sign-in check reaches the API.
import { render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CONFIG, mockApi } from './test/mockApi'
import App from './App'

beforeEach(() => {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduce'), media: q, addEventListener() {}, removeEventListener() {} }))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
})

function openSignedOut(address: string) {
  window.history.replaceState(null, '', address)
  const f = mockApi({
    'GET /auth/me': { user: null }, 'GET /auth/config': CONFIG,
    'GET /showcase': { tables: [], sources: [], preview: null, trace: null }, 'GET /meta/release': { version: 'unreleased' },
  })
  render(<App />)
  return f
}

const here = () => window.location.pathname + window.location.search
const loginFor = (next: string) => `/login?${new URLSearchParams({ next })}`

const GUARDED = [
  '/db', '/db/search?q=steel', '/db/activity', '/db/query', '/db/visualize', '/db/schema', '/db/add', '/db/pending',
  '/db/t/vehicle', '/db/t/vehicle/CS-A-BEV',
  '/tools', '/tools/compare', '/tools/battery', '/tools/scenarios', '/tools/map', '/tools/quality', '/tools/contribute',
  '/tools/provenance', '/tools/review', '/tools/about',
]

describe('signed out, every data page sends the visitor to sign in first', () => {
  it.each(GUARDED)('%s', async (address) => {
    const f = openSignedOut(address)
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy()
    expect(here()).toBe(loginFor(address))
    const asked = f.mock.calls.map(([u]) => new URL(String(u)).pathname)
    expect(asked.every((p) => p.startsWith('/auth/'))).toBe(true)
  })

  it.each(['compare', 'battery', 'scenarios', 'map', 'quality', 'contribute', 'provenance', 'review', 'about'])(
    'the old address /%s goes the same way', async (old) => {
      openSignedOut(`/${old}`)
      await screen.findByRole('heading', { name: 'Welcome back' })
      expect(here()).toBe(loginFor(`/tools/${old}`))
    })

  it('an unknown address goes to the public home page', async () => {
    openSignedOut('/nothing-here')
    await waitFor(() => expect(here()).toBe('/'))
    expect(screen.getAllByRole('link', { name: 'Try database' })[0].getAttribute('href')).toBe('/login?next=%2Fdb')
  })
})
