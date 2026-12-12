// @vitest-environment jsdom
// Route audit: no page that shows data opens without a sign-in, whatever address is typed in. A signed-out visitor
// lands on /login with the address they asked for as ?next=, and nothing but the sign-in check (and the public site
// banner the shared top bar reads) reaches the API. An address that leads nowhere says so.
import { render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CONFIG, mockApi, USERS } from './test/mockApi'
import App from './App'

beforeEach(() => {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduce'), media: q, addEventListener() {}, removeEventListener() {} }))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
})

function openSignedOut(address: string) {
  window.history.replaceState(null, '', address)
  const f = mockApi({
    'GET /auth/me': { user: null }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' },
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
    expect(asked.every((p) => p.startsWith('/auth/') || p === '/site/banner')).toBe(true)
  })

  it.each(['compare', 'battery', 'scenarios', 'map', 'quality', 'contribute', 'provenance', 'review', 'about'])(
    'the old address /%s goes the same way', async (old) => {
      openSignedOut(`/${old}`)
      await screen.findByRole('heading', { name: 'Welcome back' })
      expect(here()).toBe(loginFor(`/tools/${old}`))
    })

  it('an unknown address says "not found" under the shared top bar, with ways forward (no silent redirect)', async () => {
    const f = openSignedOut('/nothing-here')
    expect(await screen.findByRole('heading', { name: 'That page could not be found', level: 1 })).toBeTruthy()
    expect(here()).toBe('/nothing-here')
    await waitFor(() => expect(document.title).toBe('Page not found · BharatLCA'))
    expect(screen.getByRole('link', { name: 'Go to the home page' }).getAttribute('href')).toBe('/')
    expect(within(screen.getByRole('navigation', { name: 'Site' })).getAllByRole('link').map((a) => a.textContent)).toEqual(['Home', 'Database', 'Calculator', 'Docs'])
    const asked = f.mock.calls.map(([u]) => new URL(String(u)).pathname)
    expect(asked.every((p) => p.startsWith('/auth/') || p === '/site/banner')).toBe(true)
  })
})

describe('signed in, the calculator', () => {
  function openAsGuest(address: string) {
    window.history.replaceState(null, '', address)
    mockApi({
      'GET /auth/me': { user: USERS.guest }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' },
      'GET /quality/summary': { n_processes: 49, n_exchanges: 130, synthetic_count: 0 },
      'GET /meta/release': { version: 'unreleased' }, 'GET /sources': [],
    })
    render(<App />)
  }

  it('names the browser tab after the open page', async () => {
    openAsGuest('/tools/about')
    await waitFor(() => expect(document.title).toBe('About · BharatLCA'))
    expect(within(await screen.findByRole('navigation', { name: 'Calculator pages' })).getByRole('link', { name: 'About' }).getAttribute('aria-current')).toBe('page')
  })

  it('an address that is not one of its pages says so inside the calculator frame', async () => {
    openAsGuest('/tools/nothing-here')
    expect(await screen.findByRole('heading', { name: 'That page could not be found', level: 1 })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Go to the calculator' }).getAttribute('href')).toBe('/tools')
    expect(screen.getByRole('navigation', { name: 'Calculator pages' })).toBeTruthy()
    await waitFor(() => expect(document.title).toBe('Page not found · BharatLCA'))
  })

  it('a page for editors tells a guest why it is closed, inside the frame', async () => {
    openAsGuest('/tools/contribute')
    expect(await screen.findByRole('heading', { name: 'Read & write access needed', level: 1 })).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'Calculator pages' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Sign in with an account' }).getAttribute('href')).toBe('/login?next=%2Ftools%2Fcontribute&reason=denied')
  })
})

