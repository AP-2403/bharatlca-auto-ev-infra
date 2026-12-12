// @vitest-environment jsdom
// The public landing page: what it asks the API for (only the public showcase and release metadata), the header
// (Sign in, or who is signed in and what they may do), and where "Open the database" goes (sign-in first).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import { AuthProvider } from '../auth/AuthContext'
import Landing from './Landing'

const SHOWCASE = {
  tables: [
    { name: 'process', kind: 'table', rows: 42, columns: 9, primary_key: ['id'], links_out: [], links_in: [] },
    { name: 'provenance', kind: 'table', rows: 310, columns: 12, primary_key: ['id'], links_out: [], links_in: [] },
    { name: 'source', kind: 'table', rows: 75, columns: 8, primary_key: ['id'], links_out: [], links_in: [] },
    { name: 'vehicle', kind: 'table', rows: 7, columns: 20, primary_key: ['id'], links_out: [], links_in: [] },
  ],
  sources: [
    { id: 'S1', title: 'CEA baseline', publisher: 'Central Electricity Authority', tier: 1, licence: 'GODL', status: 'loaded' },
    { id: 'S2', title: 'Steel', publisher: 'Ministry of Steel', tier: 1, licence: 'GODL', status: 'loaded' },
    { id: 'S3', title: 'Planned', publisher: 'Not yet downloaded', tier: 1, licence: 'GODL', status: 'to_download' },
  ],
  preview: {
    table: 'process', total: 42, limit: 6, offset: 0, columns: ['id', 'name', 'tech_route', 'gapfill_level'], primary_key: ['id'],
    rows: [{ _pk: 'P-1', id: 'P-1', name: 'Cell assembly', tech_route: 'NMC', gapfill_level: 0 }],
  },
  trace: null,
}

beforeEach(() => {
  // reduced motion: numbers show at once and the canvas and scroll effects stay off (jsdom has no matchMedia)
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduce'), media: q, addEventListener() {}, removeEventListener() {} }))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null) // no canvas in jsdom
})

function renderLanding(user: unknown) {
  const f = mockApi({
    'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'POST /auth/logout': { status: 204 },
    'GET /site/banner': { on: false, text: '', tone: 'info' },
    'GET /showcase': SHOWCASE,
    'GET /meta/release': { version: 'v0.3.0', doi: '10.5281/zenodo.1' },
  })
  render(<MemoryRouter initialEntries={['/']}><AuthProvider><Landing /></AuthProvider></MemoryRouter>)
  return f
}

const header = () => screen.getByRole('banner')
const paths = (f: ReturnType<typeof mockApi>) => f.mock.calls.map(([u]) => new URL(String(u)).pathname)

describe('Landing', () => {
  it.each([['signed out', null], ['signed in', USERS.admin]])('asks only /showcase and /meta/release for data (%s)', async (_s, user) => {
    const f = renderLanding(user)
    expect(await screen.findByText('Cell assembly')).toBeTruthy()
    await screen.findByText('10.5281/zenodo.1')
    // besides the sign-in check, and the public site banner the shared top bar reads once per visit
    expect(new Set(paths(f).filter((p) => p !== '/site/banner'))).toEqual(new Set(['/auth/me', '/auth/config', '/showcase', '/meta/release']))
    expect(paths(f).filter((p) => p.startsWith('/db') || p.startsWith('/sources') || p.startsWith('/provenance'))).toEqual([])
  })

  it('shows the showcase numbers and publishers', async () => {
    renderLanding(null)
    expect(await screen.findByText('processes modelled')).toBeTruthy()
    expect(screen.getByText('310')).toBeTruthy()
    expect(screen.getAllByText('Ministry of Steel').length).toBeGreaterThan(0)
    // sources that are only planned are not counted as publishers
    expect(screen.queryByText('Not yet downloaded')).toBeNull()
    expect(screen.getByText(/process · 42 records/)).toBeTruthy()
  })

  it('the sources figure is the database\'s own count of its source table, not the longer list of planned sources', async () => {
    renderLanding(null)
    const label = await screen.findByText('sources on record')
    expect(within(label.parentElement!).getByText('75')).toBeTruthy() // the list in the page has 3 entries, the table 75
  })

  it('signed out: the header offers "Sign in" (back to this page) and no database button', async () => {
    renderLanding(null)
    const signIn = await within(header()).findByRole('link', { name: 'Sign in' })
    expect(signIn.getAttribute('href')).toBe('/login?next=%2F')
    expect(within(header()).queryByRole('link', { name: /Open database|Try database/ })).toBeNull()
  })

  it.each([
    ['guest', USERS.guest, 'Guest', 'Guest · read-only access'],
    ['read-only account', USERS.user, 'Riya Reader', 'Read-only access'],
    ['admin', USERS.admin, 'Asha Admin', 'Full access (admin)'],
  ] as const)('signed in as a %s: the header shows the name, with the access in the account menu, not "Sign in"', async (_who, user, name, access) => {
    renderLanding(user)
    const account = await screen.findByRole('button', { name: `Account menu: ${name}` })
    expect(header().contains(account)).toBe(true)
    expect(within(account).getByText(name)).toBeTruthy()
    fireEvent.click(account)
    expect(within(screen.getByRole('dialog', { name: 'Your account' })).getByText(access)).toBeTruthy()
    expect(within(header()).queryByRole('link', { name: 'Sign in' })).toBeNull()
    expect(within(header()).queryByRole('link', { name: /Open database|Try database/ })).toBeNull()
  })

  it.each([['signed out', null], ['signed in', USERS.user]])('every "Open the database" button goes to the sign-in page first, then /db (%s)', async (_s, user) => {
    renderLanding(user)
    await screen.findByText('Cell assembly')
    const tries = screen.getAllByRole('link', { name: 'Open the database' }).filter((a) => a.classList.contains('btn'))
    expect(tries.length).toBe(3) // hero, database preview, closing section
    for (const a of tries) expect(a.getAttribute('href')).toBe('/login?next=%2Fdb')
    expect(screen.queryByRole('link', { name: /Try database/ })).toBeNull()
  })

  it('still shows the page when the showcase cannot be loaded', async () => {
    mockApi({
      'GET /auth/me': { user: null }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' },
      'GET /showcase': { status: 500, body: { detail: 'down' } }, 'GET /meta/release': { status: 500, body: {} },
    })
    render(<MemoryRouter><AuthProvider><Landing /></AuthProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getAllByRole('link', { name: 'Open the database' }).length).toBeGreaterThan(0))
    expect(screen.queryByText('processes modelled')).toBeNull()
  })

  it('signed in: "Sign out" in the header ends the session and offers "Sign in" again, staying on this page', async () => {
    const f = renderLanding(USERS.user)
    fireEvent.click(await within(header()).findByRole('button', { name: 'Sign out' }))
    expect(await within(header()).findByRole('link', { name: 'Sign in' })).toBeTruthy()
    expect(callsTo(f, 'POST /auth/logout')[0].init?.credentials).toBe('include')
  })
})
