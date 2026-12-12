// @vitest-environment jsdom
// The settings page: which sections each role sees, admin sections hidden from everyone else, a new API token shown
// once, a role change that asks first, a refusal (the last admin) in plain words, and personal settings saved.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { type Routes as ApiRoutes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import SettingsPage from './SettingsPage'

const PROFILE = (u: { id: number | null; email: string | null; name: string; role: string }) => ({
  id: u.id, email: u.email, name: u.name, role: u.role, provider: 'password', created_at: '2026-11-01T10:00:00Z',
  last_login_at: '2026-12-12T09:00:00Z', has_password: true, can_write: u.role !== 'user', can_approve: u.role === 'admin',
})

function Where() {
  const at = useLocation()
  return <p data-testid="where">{at.pathname}</p>
}

function renderSettings(user: unknown, at: string, api: ApiRoutes = {}) {
  const f = mockApi({
    'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' },
    'GET /db/tables': [], ...api,
  })
  render(
    <MemoryRouter initialEntries={[at]}>
      <AuthProvider>
        <Routes>
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/settings/:section" element={<SettingsPage />} />
          <Route path="/" element={<Where />} />
          <Route path="/login" element={<Where />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
  return f
}

const sectionNames = () => within(screen.getByRole('navigation', { name: 'Settings sections' })).getAllByRole('link').map((a) => a.textContent)
/** Opens the "More" menu of one account's row (switch off, reset password and delete live in it). */
const openMore = (row: HTMLElement) => fireEvent.click(within(row).getByRole('button', { name: /^More/ }))
const PERSONAL = ['Profile', 'Password & security', 'Appearance', 'Query', 'API tokens', 'Your data']
const ADMIN = ['Users & roles', 'Sessions', 'Sign-in & access', 'Limits', 'Site', 'Account activity', 'Database']

describe('SettingsPage: sections by role', () => {
  it('a guest sees Appearance and an invitation to create an account, nothing else', async () => {
    renderSettings(USERS.guest, '/settings')
    expect(await screen.findByRole('heading', { name: 'Appearance', level: 1 })).toBeTruthy()
    expect(sectionNames()).toEqual(['Appearance'])
    expect(screen.queryByRole('heading', { name: 'Administration' })).toBeNull()
    expect(screen.getByRole('heading', { name: 'Create an account to save settings' })).toBeTruthy()
    expect(screen.getByText(/kept in this browser only/)).toBeTruthy()
  })

  it.each([['user', USERS.user], ['editor', USERS.editor]] as const)('a %s sees the personal sections and no Administration', async (_r, user) => {
    renderSettings(user, '/settings', { 'GET /me/profile': PROFILE(user) })
    expect(await screen.findByRole('heading', { name: 'Profile', level: 1 })).toBeTruthy()
    expect(sectionNames()).toEqual(PERSONAL)
    expect(screen.queryByRole('heading', { name: 'Administration' })).toBeNull()
    expect(screen.queryByRole('option', { name: 'Users & roles' })).toBeNull()       // not in the phone menu either
  })

  it('an admin also sees the Administration group', async () => {
    renderSettings(USERS.admin, '/settings', { 'GET /me/profile': PROFILE(USERS.admin) })
    await screen.findByRole('heading', { name: 'Profile', level: 1 })
    expect(sectionNames()).toEqual([...PERSONAL, ...ADMIN])
    expect(screen.getByRole('heading', { name: 'Administration' })).toBeTruthy()
  })

  it.each([['user', USERS.user], ['editor', USERS.editor], ['guest', USERS.guest]] as const)(
    'an admin section opened by address shows a calm note to a %s and asks the API nothing', async (_r, user) => {
      const f = renderSettings(user, '/settings/users')
      expect(await screen.findByRole('heading', { name: 'Admins only' })).toBeTruthy()
      expect(callsTo(f, 'GET /admin/users')).toHaveLength(0)
      expect(screen.queryByRole('heading', { name: 'Users & roles' })).toBeNull()
    })

  it('a guest who opens an account section is invited to create an account', async () => {
    const f = renderSettings(USERS.guest, '/settings/tokens')
    expect(await screen.findByRole('heading', { name: 'Create an account to save settings' })).toBeTruthy()
    expect(callsTo(f, 'GET /me/tokens')).toHaveLength(0)
  })
})

describe('SettingsPage: API tokens', () => {
  it('shows a new token once, with Copy, and never again after Done', async () => {
    let tokens: unknown[] = []
    const f = renderSettings(USERS.user, '/settings/tokens', {
      'GET /me/tokens': () => tokens,
      'POST /me/tokens': () => {
        tokens = [{ id: 4, name: 'Notebook', prefix: 'blca_AbC', created_at: '2026-12-12T09:00:00Z', expires_at: '2027-01-11T09:00:00Z', last_used_at: null, revoked: false }]
        return { status: 201, body: { id: 4, name: 'Notebook', prefix: 'blca_AbC', expires_at: '2027-01-11T09:00:00Z', token: 'blca_AbCdEfSecretValue123' } }
      },
    })
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Notebook' } })
    fireEvent.change(screen.getByLabelText('Expires after'), { target: { value: '90' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create token' }))
    expect(await screen.findByText('blca_AbCdEfSecretValue123')).toBeTruthy()
    expect(screen.getByText(/shown only this once/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Copy' })).toBeTruthy()
    expect(callsTo(f, 'POST /me/tokens')[0].body).toEqual({ name: 'Notebook', days: 90 })
    // the list shows only the start of it
    expect(await screen.findByText('blca_AbC…')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Done, I have copied it' }))
    expect(screen.queryByText('blca_AbCdEfSecretValue123')).toBeNull()
    expect(screen.getByRole('button', { name: 'Create token' })).toBeTruthy()
  })
})

describe('SettingsPage: users and roles (admin)', () => {
  const people = [
    { id: 1, email: 'admin@example.org', name: 'Asha Admin', role: 'admin', provider: 'password', disabled: false, created_at: null, last_login_at: null, sessions: 1 },
    { id: 5, email: 'ravi@example.org', name: 'Ravi', role: 'user', provider: 'password', disabled: false, created_at: null, last_login_at: null, sessions: 0 },
  ]

  it('asks before changing a role, then sends only the new role', async () => {
    const f = renderSettings(USERS.admin, '/settings/users', {
      'GET /admin/users': people,
      'PATCH /admin/users/5': { ...people[1], role: 'editor' },
    })
    const select = await screen.findByLabelText('Role of Ravi')
    // your own role cannot be changed
    expect((screen.getByLabelText('Role of Asha Admin') as HTMLSelectElement).disabled).toBe(true)
    fireEvent.change(select, { target: { value: 'editor' } })
    const confirm = screen.getByRole('group', { name: 'Confirm the role change' })
    expect(confirm.textContent).toContain('Change Ravi from Read-only to Read & write?')
    expect(callsTo(f, 'PATCH /admin/users/5')).toHaveLength(0)
    fireEvent.click(within(confirm).getByRole('button', { name: 'Change role' }))
    await waitFor(() => expect(callsTo(f, 'PATCH /admin/users/5')).toHaveLength(1))
    expect(callsTo(f, 'PATCH /admin/users/5')[0].body).toEqual({ role: 'editor' })
    expect(await screen.findByText('Ravi is now Read & write.')).toBeTruthy()
    // the question and its buttons are gone: the focus is back on the row's role menu
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText('Role of Ravi')))
  })

  it('Cancel leaves the role as it was', async () => {
    const f = renderSettings(USERS.admin, '/settings/users', { 'GET /admin/users': people })
    fireEvent.change(await screen.findByLabelText('Role of Ravi'), { target: { value: 'admin' } })
    fireEvent.click(within(screen.getByRole('group', { name: 'Confirm the role change' })).getByRole('button', { name: 'Cancel' }))
    expect((screen.getByLabelText('Role of Ravi') as HTMLSelectElement).value).toBe('user')
    expect(callsTo(f, 'PATCH /admin/users/5')).toHaveLength(0)
    expect(document.activeElement).toBe(screen.getByLabelText('Role of Ravi'))
  })

  it('shows the last-admin refusal in plain words', async () => {
    renderSettings(USERS.admin, '/settings/users', {
      'GET /admin/users': people,
      'PATCH /admin/users/5': { status: 409, body: { detail: 'You are the last admin. Make someone else admin first.' } },
    })
    fireEvent.change(await screen.findByLabelText('Role of Ravi'), { target: { value: 'editor' } })
    fireEvent.click(within(screen.getByRole('group', { name: 'Confirm the role change' })).getByRole('button', { name: 'Change role' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toBe('You are the last admin. Make someone else admin first.')
    expect(alert.textContent).not.toMatch(/409|Error/)
  })

  it('shows a temporary password once after "Reset password"', async () => {
    renderSettings(USERS.admin, '/settings/users', { 'GET /admin/users': people, 'POST /admin/users/5/reset-password': { temp_password: 'Tmp-91x-QQ' } })
    await screen.findByLabelText('Role of Ravi')
    openMore((await screen.findByLabelText('Role of Ravi')).closest('li') as HTMLElement)
    fireEvent.click(screen.getByRole('button', { name: 'Reset password' }))
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    expect(await screen.findByText('Tmp-91x-QQ')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Done, I have copied it' }))
    expect(screen.queryByText('Tmp-91x-QQ')).toBeNull()
  })
})

describe('SettingsPage: your data', () => {
  it('deleting the last admin account is refused in plain words and nobody is signed out', async () => {
    const f = renderSettings(USERS.admin, '/settings/data', {
      'GET /me/profile': PROFILE(USERS.admin),
      'DELETE /me': { status: 409, body: { detail: 'You are the last admin. Make someone else admin first.' } },
    })
    fireEvent.change(await screen.findByLabelText('Your password'), { target: { value: 'secret-pass' } })
    const go = screen.getByRole('button', { name: 'Delete my account' }) as HTMLButtonElement
    expect(go.disabled).toBe(true)                                // DELETE is not typed yet
    fireEvent.change(screen.getByLabelText('Type DELETE to confirm'), { target: { value: 'DELETE' } })
    fireEvent.click(go)
    expect((await screen.findByRole('alert')).textContent).toBe('You are the last admin. Make someone else admin first.')
    expect(callsTo(f, 'DELETE /me')[0].body).toEqual({ password: 'secret-pass', confirm: 'DELETE' })
    expect(callsTo(f, 'POST /auth/logout')).toHaveLength(0)
  })
})

describe('SettingsPage: appearance', () => {
  it('an account saves a change to the server and the page follows it at once', async () => {
    const f = renderSettings({ ...USERS.user, prefs: { page_size: 100 } }, '/settings/appearance', {
      'PUT /me/prefs': (init: RequestInit | undefined) => JSON.parse(String(init?.body)),
    })
    const group = await screen.findByRole('radiogroup', { name: 'Number format' })
    expect(screen.getByText('12,34,567')).toBeTruthy()
    fireEvent.click(within(group).getByRole('radio', { name: '1,234,567 (international)' }))
    await waitFor(() => expect(callsTo(f, 'PUT /me/prefs')).toHaveLength(1))
    // the whole set is sent, so nothing chosen earlier is lost
    expect(callsTo(f, 'PUT /me/prefs')[0].body).toEqual({ page_size: 100, number_format: 'international' })
    expect(await screen.findByText('1,234,567')).toBeTruthy()
    expect(await screen.findByText('Saved to your account.')).toBeTruthy()
    fireEvent.click(within(screen.getByRole('radiogroup', { name: 'Density' })).getByRole('radio', { name: 'Compact' }))
    await waitFor(() => expect(document.documentElement.getAttribute('data-density')).toBe('compact'))
  })

  it('a guest keeps the choices in this browser and asks the API nothing', async () => {
    const f = renderSettings(USERS.guest, '/settings/appearance')
    fireEvent.change(await screen.findByLabelText('Rows per page'), { target: { value: '200' } })
    await waitFor(() => expect(JSON.parse(localStorage.getItem('bharatlca.prefs') ?? '{}')).toEqual({ page_size: 200 }))
    expect(callsTo(f, 'PUT /me/prefs')).toHaveLength(0)
    expect(await screen.findByText('Saved in this browser.')).toBeTruthy()
  })

  it('puts a refused save back and says so', async () => {
    renderSettings(USERS.user, '/settings/appearance', { 'PUT /me/prefs': { network: true } })
    const select = await screen.findByLabelText('Start page') as HTMLSelectElement
    fireEvent.change(select, { target: { value: '/db/query' } })
    expect((await screen.findByRole('alert')).textContent).toMatch(/Cannot reach the server/)
    expect(select.value).toBe('/db')
  })
})
