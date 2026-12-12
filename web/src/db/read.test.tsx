// @vitest-environment jsdom
// Database reading screens: the frame's side list and phone search, the change log in plain words with names kept
// from guests, numbered options in column comments, and a record that does not exist.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { callsTo, CONFIG, mockApi, USERS, type Routes as ApiRoutes } from '../test/mockApi'
import DbActivity from './DbActivity'
import DbLayout from './DbLayout'
import DbRecord from './DbRecord'
import { actionLabel, actorOf, optionList } from './read'
import { Value } from './shared'

const BANNER_OFF = { on: false, text: '', tone: 'info' }
const TABLES = [
  { name: 'process', rows: 49, description: 'Processes' },
  { name: 'audit_log', rows: 23, description: 'Every change' },
  { name: 'release', rows: 0, description: 'Published releases' },
]

function Where() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

function withAuth(user: (typeof USERS)[keyof typeof USERS], routes: ApiRoutes, at: string, page: React.ReactNode) {
  const f = mockApi({ 'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /site/banner': BANNER_OFF, ...routes })
  render(
    <MemoryRouter initialEntries={[at]}>
      <AuthProvider>
        {page}
        <Where />
      </AuthProvider>
    </MemoryRouter>,
  )
  return f
}

afterEach(() => { document.title = '' })

describe('read.ts', () => {
  it('turns stored actions into plain words, and unknown ones into readable ones', () => {
    expect(actionLabel('signoff_source')).toBe('Signed off a source')
    expect(actionLabel('4_approved')).toBe('Approved a submission')
    expect(actionLabel('9_new_thing')).toBe('New thing')
  })

  it('keeps people’s names from guests and read-only accounts, never from editors', () => {
    expect(actorOf('Ayyam', 'signoff_source', false)).toEqual({ label: 'A reviewer', machine: false, hidden: true })
    expect(actorOf('Ayyam', '1_template_submitted', false).label).toBe('A contributor')
    expect(actorOf('Ayyam', 'signoff_source', true)).toEqual({ label: 'Ayyam', machine: false, hidden: false })
    expect(actorOf('etl:ingestion.etl.brsr', 'load_template', false)).toEqual({ label: 'Automated import', machine: true, hidden: false })
  })

  it('splits a comment that lists numbered options, and leaves other comments alone', () => {
    const list = optionList('How the data was filled in: 1 Indian value for this place and year, 2 Indian value adjusted, 3 Indian company report, 4 international stand-in re-run with Indian energy, 5 estimate (never used for headline results).')
    expect(list?.intro).toBe('How the data was filled in:')
    expect(list?.items.map((i) => i.n)).toEqual(['1', '2', '3', '4', '5'])
    expect(list?.items[3].text).toBe('international stand-in re-run with Indian energy')
    expect(optionList('How trustworthy the source is: 1 best, 5 worst.')).toBeNull()
    expect(optionList('Where an emission goes, such as air; empty for products.')).toBeNull()
  })
})

describe('DbLayout', () => {
  const routes: ApiRoutes = { 'GET /db/tables': TABLES }
  const page = (
    <Routes>
      <Route path="/db" element={<DbLayout />}>
        <Route index element={<p>home</p>} />
      </Route>
    </Routes>
  )

  it('lists sections in the shared words, full tables, then empty ones; a guest does not see the system log', async () => {
    withAuth(USERS.guest, routes, '/db', page)
    const side = await screen.findByRole('navigation', { name: 'Database sections and tables' })
    await within(side).findByRole('link', { name: /^process/ })
    const links = within(side).getAllByRole('link').map((a) => a.textContent)
    expect(links.slice(0, 6)).toEqual(['Overview', 'Search', 'Query', 'Charts', 'How tables connect', 'Data changes'])
    expect(links).not.toContain('Submissions')
    expect(within(side).getByText('Empty for now')).toBeTruthy()
    expect(links.join(' ')).not.toMatch(/audit_log/)
    expect(links.indexOf('release0')).toBeGreaterThan(links.indexOf('process49'))
  })

  it('shows the system log and the add-data sections to an editor', async () => {
    withAuth(USERS.editor, routes, '/db', page)
    const side = await screen.findByRole('navigation', { name: 'Database sections and tables' })
    await within(side).findByRole('link', { name: /^audit_log/ })
    expect(within(side).getByRole('link', { name: 'Submissions' }).getAttribute('href')).toBe('/db/pending')
    expect(within(side).getByRole('link', { name: 'Add data' })).toBeTruthy()
  })

  it('offers a search box above the page too (the bar folds its box away on phones)', async () => {
    withAuth(USERS.guest, routes, '/db', page)
    await screen.findByText('home')
    const boxes = screen.getAllByRole('searchbox', { name: 'Search every table' })
    expect(boxes).toHaveLength(2)
    fireEvent.change(boxes[1], { target: { value: 'steel' } })
    fireEvent.submit(boxes[1].closest('form')!)
    expect(screen.getByTestId('where').textContent).toBe('/db/search?q=steel')
  })

  it('a failed list of tables is an error with Try again, not an empty list', async () => {
    let n = 0
    withAuth(USERS.guest, { 'GET /db/tables': () => (n++ ? TABLES : { status: 503, body: { detail: 'down' } }) }, '/db', page)
    const alert = await screen.findByRole('alert')
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('home')).toBeTruthy()
  })
})

describe('DbActivity', () => {
  const entries = [
    { id: 2, actor: 'Ayyam', action: 'signoff_source', object_type: 'source', object_id: 'S1', before: null, after: { values_approved: 12, note: '' }, at: '2026-12-10T10:00:00Z', targets: [{ table: 'source', pk: 'S1', label: 'Steel report' }] },
    { id: 1, actor: 'etl:ingestion.etl.brsr', action: 'load_template', object_type: 'submission', object_id: 'P1', before: null, after: { lines: 4 }, at: '2026-12-09T10:00:00Z', targets: [] },
  ]
  const routes: ApiRoutes = { 'GET /db/activity': { total: 2, entries } }
  const page = <Routes><Route path="/db/activity" element={<DbActivity />} /></Routes>

  it('speaks in plain words and does not show a guest anyone’s name', async () => {
    withAuth(USERS.guest, routes, '/db/activity', page)
    expect(await screen.findByText('A reviewer')).toBeTruthy()
    expect(screen.queryByText('Ayyam')).toBeNull()
    expect(screen.getByRole('button', { name: 'signed off a source' })).toBeTruthy()
    expect(screen.getByText(/values approved: 12/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Automated import' })).toBeTruthy()
    const lines = [...document.querySelectorAll('.db-feed-line, .db-feed-meta')].map((p) => p.textContent).join(' ')
    expect(lines).not.toMatch(/signoff_source|values_approved|_/)
    await waitFor(() => expect(document.title).toBe('Data changes · BharatLCA'))
  })

  it('shows names to an editor, and a name filters the list', async () => {
    const f = withAuth(USERS.editor, routes, '/db/activity', page)
    fireEvent.click(await screen.findByRole('button', { name: 'Ayyam' }))
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/db/activity?actor=Ayyam'))
    await waitFor(() => expect(callsTo(f, 'GET /db/activity').some((c) => c.url.includes('actor=Ayyam'))).toBe(true))
  })
})

describe('DbRecord', () => {
  const PROCESS = {
    name: 'process', description: null, primary_key: ['id'], foreign_keys: [], referenced_by: [], indexes: [], checks: [],
    columns: [
      { name: 'id', type: 'text', category: 'text', nullable: false, description: null, default: null },
      { name: 'gapfill_level', type: 'integer', category: 'number', nullable: true, default: null,
        description: 'How the data was filled in: 1 Indian value for this place and year, 2 Indian value adjusted, 3 Indian company report, 4 international stand-in re-run with Indian energy, 5 estimate (never used for headline results).' },
    ],
  }
  const tables = [{ name: 'process', rows: 49, description: null }]
  const page = (
    <Routes>
      <Route element={<Outlet context={{ tables }} />}>
        <Route path="/db/t/:table/*" element={<DbRecord />} />
      </Route>
    </Routes>
  )

  it('lists numbered options of a column and marks the record’s own', async () => {
    withAuth(USERS.guest, {
      'GET /db/tables/process': PROCESS,
      'GET /db/tables/process/rows/al': { table: 'process', pk: 'al', label: 'Aluminium cast', record: { id: 'al', gapfill_level: 4 }, links: [], referenced_by: [], history: [] },
    }, '/db/t/process/al', page)
    const current = await screen.findByText('international stand-in re-run with Indian energy', { selector: 'li' })
    expect(current.getAttribute('aria-current')).toBe('true')
    expect(screen.getByText('· international stand-in re-run with Indian energy')).toBeTruthy()
  })

  it('a record that does not exist is a calm not-found page with a way back and a search', async () => {
    withAuth(USERS.guest, {
      'GET /db/tables/process': PROCESS,
      'GET /db/tables/process/rows/nope': { status: 404, body: { detail: "no process 'nope'" } },
    }, '/db/t/process/nope', page)
    expect(await screen.findByRole('heading', { name: 'No process called “nope”' })).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('link', { name: 'Back to process' }).getAttribute('href')).toBe('/db/t/process')
    expect(screen.getByRole('link', { name: 'Search for “nope”' })).toBeTruthy()
    expect(screen.queryByText(/no process 'nope'/)).toBeNull()
  })
})

describe('Value', () => {
  const col = (name: string) => ({ name, type: 'double precision', nullable: true, category: 'number' as const })
  const shown = (value: unknown, name?: string) => {
    const { container, unmount } = render(<MemoryRouter><Value value={value} column={name ? col(name) : undefined} /></MemoryRouter>)
    const text = container.textContent
    unmount()
    return text
  }

  it('groups an amount and keeps every decimal, but shows ids, codes and years as stored', () => {
    expect(shown(1234567.125, 'mass_kg')).toBe('12,34,567.125')
    expect(shown(0.000123, 'ef_production')).toBe('0.000123')
    expect(shown(2024, 'year')).toBe('2024')
    expect(shown(12345, 'id')).toBe('12345')
    expect(shown(12345, 'source_id')).toBe('12345')
    expect(shown(12345)).toBe('12345')
  })
})
