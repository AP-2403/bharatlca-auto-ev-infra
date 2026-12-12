// @vitest-environment jsdom
// Query console: saving a query on the account and opening it again, the default row limit from Settings, and no
// saving for a guest.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { type Routes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import DbQuery from './DbQuery'

const INFO = { query: { timeout_s: 5, max_rows: 1000, max_chars: 20000 } }
const SAVED = { id: 7, name: 'Grid 2030', sql: 'SELECT state_code, ef_consumption FROM grid_factor WHERE year = 2030', created_at: '2026-12-01T10:00:00Z', updated_at: '2026-12-01T10:00:00Z' }

function renderQuery(user: unknown, at = '/db/query', api: Routes = {}) {
  const f = mockApi({
    'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /db/info': INFO, 'GET /db/query/examples': [], 'GET /db/schema': { tables: [] }, ...api,
  })
  render(<MemoryRouter initialEntries={[at]}><AuthProvider><DbQuery /></AuthProvider></MemoryRouter>)
  return f
}

describe('DbQuery: the editor', () => {
  it('keeps what was typed when the page is opened again in the same tab', async () => {
    sessionStorage.clear()
    renderQuery(USERS.guest)
    fireEvent.change(await screen.findByLabelText('SQL query'), { target: { value: 'SELECT 42' } })
    cleanup()
    renderQuery(USERS.guest)
    expect(((await screen.findByLabelText('SQL query')) as HTMLTextAreaElement).value).toBe('SELECT 42')
    sessionStorage.clear()
  })
})

describe('DbQuery: saved queries', () => {
  it('saves the query in the editor under a name and lists it under Saved', async () => {
    let list: unknown[] = []
    const f = renderQuery(USERS.user, '/db/query', {
      'GET /me/queries': () => list,
      'POST /me/queries': (init: RequestInit | undefined) => { const b = JSON.parse(String(init?.body)); list = [{ ...SAVED, id: 8, ...b }]; return { status: 201, body: list[0] } },
    })
    await waitFor(() => expect(callsTo(f, 'GET /me/queries')).toHaveLength(1))
    fireEvent.change(screen.getByLabelText('SQL query'), { target: { value: 'SELECT 1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'One' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(callsTo(f, 'POST /me/queries')).toHaveLength(1))
    expect(callsTo(f, 'POST /me/queries')[0].body).toEqual({ name: 'One', sql: 'SELECT 1' })
    // the Saved panel opens with the new query in it
    const panel = await screen.findByRole('button', { name: /One/ })
    expect(panel.textContent).toContain('SELECT 1')
    expect(within(screen.getByRole('radiogroup', { name: 'Side panel' })).getByRole('radio', { name: 'Saved', checked: true })).toBeTruthy()
  })

  it('opens a saved query from Settings (?saved=) in the editor without running it', async () => {
    const f = renderQuery(USERS.user, '/db/query?saved=7', { 'GET /me/queries': [SAVED] })
    await waitFor(() => expect((screen.getByLabelText('SQL query') as HTMLTextAreaElement).value).toBe(SAVED.sql))
    expect(callsTo(f, 'POST /db/query')).toHaveLength(0)
  })

  it('loads a query from the Saved panel into the editor', async () => {
    renderQuery(USERS.editor, '/db/query', { 'GET /me/queries': [SAVED] })
    fireEvent.click(await screen.findByRole('radio', { name: 'Saved' }))
    fireEvent.click(await screen.findByRole('button', { name: /Grid 2030/ }))   // the saved list arrives after the tab opens
    expect((screen.getByLabelText('SQL query') as HTMLTextAreaElement).value).toBe(SAVED.sql)
  })

  it('offers no saving to a guest and asks the API for nothing saved', async () => {
    const f = renderQuery(USERS.guest)
    await screen.findByRole('heading', { name: 'Query' })
    await new Promise((r) => setTimeout(r, 20))
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Saved/ })).toBeNull()
    expect(callsTo(f, 'GET /me/queries')).toHaveLength(0)
  })

  it('starts the row limit at the default chosen in Settings', async () => {
    renderQuery({ ...USERS.user, prefs: { query_limit: 250 } }, '/db/query', { 'GET /me/queries': [] })
    const rows = await screen.findByLabelText('Rows') as HTMLSelectElement
    await waitFor(() => expect(rows.value).toBe('250'))
    expect([...rows.options].map((o) => o.value)).toEqual(['100', '250', '500', '1000'])
  })
})
