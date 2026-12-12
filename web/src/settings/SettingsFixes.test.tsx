// @vitest-environment jsdom
// Settings page details found in review: a first password is followed by the "current password" form, "Back to
// default" keeps the other unsaved changes, the banner draft survives an unrelated reload, row feedback and temporary
// passwords sit in their own row, confirm steps keep the keyboard focus, help is linked to its input, the activity
// log speaks plain words, and the section list sticks under the real height of the top bar.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { type Routes as ApiRoutes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import SettingsPage from './SettingsPage'

const PROFILE = (u: { id: number | null; email: string | null; name: string; role: string }, extra = {}) => ({
  id: u.id, email: u.email, name: u.name, role: u.role, provider: 'password', created_at: '2026-11-01T10:00:00Z',
  last_login_at: '2026-12-12T09:00:00Z', has_password: true, can_write: u.role !== 'user', can_approve: u.role === 'admin', ...extra,
})

/** Opens the "More" menu of one account's row (switch off, reset password and delete live in it). */
const openMore = (row: HTMLElement) => fireEvent.click(within(row).getByRole('button', { name: /^More/ }))

function renderSettings(user: unknown, at: string, api: ApiRoutes = {}) {
  const f = mockApi({
    'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' },
    'GET /db/tables': [], ...api,
  })
  render(
    <MemoryRouter initialEntries={[at]}>
      <AuthProvider>
        <Routes>
          <Route path="/settings/:section" element={<SettingsPage />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
  return f
}

afterEach(() => vi.unstubAllGlobals())

const people = [
  { id: 1, email: 'admin@example.org', name: 'Asha Admin', role: 'admin', provider: 'password', disabled: false, created_at: null, last_login_at: null, sessions: 1 },
  { id: 5, email: 'ravi@example.org', name: 'Ravi', role: 'user', provider: 'password', disabled: false, created_at: null, last_login_at: null, sessions: 0 },
  { id: 6, email: 'mina@example.org', name: 'Mina', role: 'editor', provider: 'password', disabled: false, created_at: null, last_login_at: null, sessions: 2 },
]

const setting = (key: string, label: string, value: unknown, def: unknown, extra = {}) => ({
  key, label, value, default: def, group: key.split('.')[0], help: `${label} help.`, updated_at: null, updated_by_label: null, ...extra,
})

describe('Password & security: a first password', () => {
  it('after a Google account sets a password, the form asks for the current one next time', async () => {
    let hasPassword = false
    const f = renderSettings({ ...USERS.user, provider: 'google' }, '/settings/security', {
      'GET /me/profile': () => PROFILE(USERS.user, { provider: 'google', has_password: hasPassword }),
      'GET /me/sessions': [],
      'POST /me/password': () => { hasPassword = true; return { status: 204 } },
    })
    expect(await screen.findByRole('heading', { name: 'Set a password' })).toBeTruthy()
    expect(screen.queryByLabelText('Current password')).toBeNull()
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'first-pass-1' } })
    fireEvent.change(screen.getByLabelText('New password again'), { target: { value: 'first-pass-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Set password' }))
    expect(await screen.findByText(/Password set\./)).toBeTruthy()
    expect(callsTo(f, 'POST /me/password')[0].body).toEqual({ new: 'first-pass-1' })
    // without leaving the section: the card now changes a password and needs the current one
    expect(await screen.findByRole('heading', { name: 'Change password' })).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'first-pass-1' } })
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'second-pass-2' } })
    fireEvent.change(screen.getByLabelText('New password again'), { target: { value: 'second-pass-2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Change password' }))
    await waitFor(() => expect(callsTo(f, 'POST /me/password')).toHaveLength(2))
    expect(callsTo(f, 'POST /me/password')[1].body).toEqual({ current: 'first-pass-1', new: 'second-pass-2' })
  })
})

describe('Sign-in & access: Back to default', () => {
  const list = [
    setting('access.password_min', 'Shortest password', 10, 8, { type: 'int', min: 8, max: 64 }),
    setting('access.session_days', 'Stay signed in (days)', 30, 14, { type: 'int', min: 1, max: 90 }),
  ]

  it('keeps the other unsaved changes, and goes live only with Save', async () => {
    const f = renderSettings(USERS.admin, '/settings/access', {
      'GET /admin/settings': list,
      'PUT /admin/settings': (init: RequestInit | undefined) => { void init; return list },
    })
    const shortest = await screen.findByLabelText('Shortest password') as HTMLInputElement
    fireEvent.change(shortest, { target: { value: '12' } })
    const row = screen.getByLabelText('Stay signed in (days)').closest('.field--row') as HTMLElement
    fireEvent.click(within(row).getByRole('button', { name: 'Back to default' }))
    // nothing sent yet, and the typed 12 is still there
    expect(callsTo(f, 'PUT /admin/settings')).toHaveLength(0)
    expect(shortest.value).toBe('12')
    expect((screen.getByLabelText('Stay signed in (days)') as HTMLInputElement).value).toBe('14')
    expect(within(row).getByText('Goes back to the default when you save.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Save 2 changes' }))
    await waitFor(() => expect(callsTo(f, 'PUT /admin/settings')).toHaveLength(1))
    expect(callsTo(f, 'PUT /admin/settings')[0].body).toEqual({ 'access.password_min': 12, 'access.session_days': null })
  })

  it('"Keep the current value" takes the reset back', async () => {
    renderSettings(USERS.admin, '/settings/access', { 'GET /admin/settings': list })
    const row = (await screen.findByLabelText('Stay signed in (days)')).closest('.field--row') as HTMLElement
    fireEvent.click(within(row).getByRole('button', { name: 'Back to default' }))
    fireEvent.click(within(row).getByRole('button', { name: 'Keep the current value' }))
    expect((screen.getByLabelText('Stay signed in (days)') as HTMLInputElement).value).toBe('30')
    expect((screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('links the help and the warning to the number box', async () => {
    renderSettings(USERS.admin, '/settings/access', { 'GET /admin/settings': list })
    const shortest = await screen.findByLabelText('Shortest password')
    const help = document.getElementById(shortest.getAttribute('aria-describedby') ?? '') as HTMLElement
    expect(help.textContent).toContain('From 8 to 64.')
    expect(help.getAttribute('aria-live')).toBe('polite')
    fireEvent.change(shortest, { target: { value: '3' } })
    expect(shortest.getAttribute('aria-invalid')).toBe('true')
    expect(help.textContent).toContain('Use a whole number from 8 to 64.')
  })
})

describe('Site: the banner draft', () => {
  it('survives the reload after switching on read-only maintenance', async () => {
    let readOnly = false
    const banner = { on: false, text: '', tone: 'info' }
    const list = () => [
      setting('site.banner', 'Site banner', banner, banner, { type: 'banner', group: 'site', max_length: 280 }),
      setting('site.read_only', 'Read-only maintenance', readOnly, false, { type: 'bool', group: 'site' }),
    ]
    const f = renderSettings(USERS.admin, '/settings/site', {
      'GET /admin/settings': list,
      'PUT /admin/settings': () => { readOnly = true; return list() },
    })
    const text = await screen.findByLabelText('Message') as HTMLTextAreaElement
    fireEvent.change(text, { target: { value: 'Maintenance from 10:00.' } })
    fireEvent.click(screen.getByRole('switch', { name: 'Read-only maintenance' }))
    fireEvent.click(screen.getByRole('button', { name: 'Switch on' }))
    expect(await screen.findByText('Read-only maintenance is on.')).toBeTruthy()
    await waitFor(() => expect(callsTo(f, 'GET /admin/settings').length).toBeGreaterThan(1))
    expect(text.value).toBe('Maintenance from 10:00.')
    expect((screen.getByRole('button', { name: 'Save banner' }) as HTMLButtonElement).disabled).toBe(false)
  })
})

describe('Users & roles: feedback where the admin is looking', () => {
  it('says so when a user is added with a chosen password', async () => {
    renderSettings(USERS.admin, '/settings/users', {
      'GET /admin/users': people,
      'POST /admin/users': { status: 201, body: { user: { ...people[1], id: 9, email: 'new@example.org' } } },
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Add user' }))
    const form = screen.getByRole('form', { name: 'Add a user' })
    fireEvent.change(within(form).getByLabelText('Email'), { target: { value: 'new@example.org' } })
    fireEvent.change(within(form).getByLabelText('Name'), { target: { value: 'Neha New' } })
    fireEvent.change(within(form).getByLabelText('Password (optional)'), { target: { value: 'long-enough-1' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Add user' }))
    expect(await screen.findByText('new@example.org can now sign in.')).toBeTruthy()
    expect(screen.queryByText(/Temporary password/)).toBeNull()
  })

  it('shows a reset password in its own row, focuses Copy, keeps an earlier one, and returns the focus after Done', async () => {
    renderSettings(USERS.admin, '/settings/users', {
      'GET /admin/users': people,
      'POST /admin/users/5/reset-password': { temp_password: 'Tmp-ravi-111' },
      'POST /admin/users/6/reset-password': { temp_password: 'Tmp-mina-222' },
    })
    const ravi = (await screen.findByLabelText('Role of Ravi')).closest('li') as HTMLElement
    const mina = screen.getByLabelText('Role of Mina').closest('li') as HTMLElement
    openMore(ravi)
    fireEvent.click(within(ravi).getByRole('button', { name: 'Reset password' }))
    fireEvent.click(within(ravi).getByRole('button', { name: 'Reset' }))
    expect(await within(ravi).findByText('Tmp-ravi-111')).toBeTruthy()
    await waitFor(() => expect(document.activeElement).toBe(within(ravi).getByRole('button', { name: 'Copy' })))
    openMore(mina)
    fireEvent.click(within(mina).getByRole('button', { name: 'Reset password' }))
    fireEvent.click(within(mina).getByRole('button', { name: 'Reset' }))
    expect(await within(mina).findByText('Tmp-mina-222')).toBeTruthy()
    // the first one is still there to copy
    expect(within(ravi).getByText('Tmp-ravi-111')).toBeTruthy()
    fireEvent.click(within(ravi).getByRole('button', { name: 'Done, I have copied it' }))
    expect(screen.queryByText('Tmp-ravi-111')).toBeNull()
    // the menu closed when the reset started: the focus comes back to "More"
    await waitFor(() => expect(document.activeElement).toBe(within(ravi).getByRole('button', { name: /^More/ })))
  })

  it('shows a refusal inside the row that was changed', async () => {
    renderSettings(USERS.admin, '/settings/users', {
      'GET /admin/users': people,
      'PATCH /admin/users/6': { status: 409, body: { detail: 'You are the last admin. Make someone else admin first.' } },
    })
    const mina = (await screen.findByLabelText('Role of Mina')).closest('li') as HTMLElement
    openMore(mina)
    fireEvent.click(within(mina).getByRole('button', { name: 'Switch off' }))
    fireEvent.click(within(mina).getByRole('button', { name: 'Switch off' }))
    expect((await within(mina).findByRole('alert')).textContent).toBe('You are the last admin. Make someone else admin first.')
  })

  it('puts the role question right after the role select in the page order, in a live region', async () => {
    renderSettings(USERS.admin, '/settings/users', { 'GET /admin/users': people })
    const select = await screen.findByLabelText('Role of Ravi')
    fireEvent.change(select, { target: { value: 'editor' } })
    const group = screen.getByRole('group', { name: 'Confirm the role change' })
    const change = within(group).getByRole('button', { name: 'Change role' })
    const focusable = Array.from((select.closest('li') as HTMLElement).querySelectorAll('select, button'))
    expect(focusable.indexOf(change)).toBe(focusable.indexOf(select) + 1)
    expect(group.parentElement?.getAttribute('aria-live')).toBe('polite')
  })
})

describe('Confirm steps keep the keyboard focus', () => {
  it('moves the focus to Cancel, names the group by its question, closes on Escape and returns the focus', async () => {
    renderSettings(USERS.admin, '/settings/users', { 'GET /admin/users': people })
    const ravi = (await screen.findByLabelText('Role of Ravi')).closest('li') as HTMLElement
    openMore(ravi)
    const del = within(ravi).getByRole('button', { name: 'Delete' })
    del.focus()
    fireEvent.click(del)
    const group = within(ravi).getByRole('group', { name: "Delete Ravi's account for good?" })
    await waitFor(() => expect(document.activeElement).toBe(within(group).getByRole('button', { name: 'Cancel' })))
    fireEvent.keyDown(document.activeElement as Element, { key: 'Escape' })
    expect(within(ravi).queryByRole('group', { name: "Delete Ravi's account for good?" })).toBeNull()
    await waitFor(() => expect(document.activeElement).toBe(within(ravi).getByRole('button', { name: 'Delete' })))
  })
})

describe('API tokens: focus', () => {
  it('focuses Copy for a new token, and the name box again after Done', async () => {
    renderSettings(USERS.user, '/settings/tokens', {
      'GET /me/tokens': [],
      'POST /me/tokens': { status: 201, body: { id: 4, name: 'Notebook', prefix: 'blca_AbC', expires_at: '2027-01-11T09:00:00Z', token: 'blca_secret' } },
    })
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Notebook' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create token' }))
    await screen.findByText('blca_secret')
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Copy' })))
    // the secret is in a labelled group, not a live region that would read it out
    expect(screen.getByText('blca_secret').closest('[role="status"]')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Done, I have copied it' }))
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText('Name')))
  })
})

describe('Activity log: plain words', () => {
  it('shows settings, roles and downloads in words, never keys or JSON', async () => {
    const rows = [
      { id: 1, at: '2026-12-12T09:00:00Z', actor_label: 'Asha Admin (#1)', action: 'setting.changed', target: 'site.banner', ip: null,
        detail: { key: 'site.banner', old: { on: false, text: '', tone: 'info' }, new: { on: true, text: 'Planned maintenance.', tone: 'warning' } } },
      { id: 2, at: '2026-12-12T09:01:00Z', actor_label: 'Asha Admin (#1)', action: 'setting.changed', target: 'site.read_only', ip: null,
        detail: { key: 'site.read_only', old: true, new: false } },
      { id: 3, at: '2026-12-12T09:02:00Z', actor_label: 'Asha Admin (#1)', action: 'role.changed', target: 'Ravi (#5)', ip: null, detail: { old: 'user', new: 'editor' } },
      { id: 4, at: '2026-12-12T09:03:00Z', actor_label: 'Asha Admin (#1)', action: 'data.exported', target: 'public.process', ip: null, detail: { table: 'process', truncated: true } },
    ]
    renderSettings(USERS.admin, '/settings/activity', { 'GET /admin/events': { total: rows.length, rows } })
    expect(await screen.findByText('Site banner: from hidden, Information to shown, Warning “Planned maintenance.”')).toBeTruthy()
    expect(screen.getByText('Read-only maintenance: from on to off')).toBeTruthy()
    expect(screen.getByText('From Read-only to Read & write')).toBeTruthy()
    const log = document.querySelector('.set-log') as HTMLElement
    expect(within(log).getByText('Table downloaded')).toBeTruthy()
    expect(within(log).getByText('Table process · first 200,000 rows only')).toBeTruthy()
    expect(log.textContent).not.toMatch(/[{}]|"on"|key:|data\.exported/)
    expect(within(screen.getByLabelText('What happened')).getByRole('option', { name: 'Table downloaded' })).toBeTruthy()
  })
})

describe('Account activity: sign-ins, days', () => {
  const ev = (id: number, at: string, action: string) => ({ id, at, actor_label: 'Ravi (#5)', action, target: null, ip: null, detail: null })
  it('asks the server to leave sign-ins out until asked, groups by day, and says so', async () => {
    const rows = [ev(2, '2026-12-12T09:05:00Z', 'password.changed'), ev(3, '2026-12-11T09:00:00Z', 'sign_out')]
    const f = renderSettings(USERS.admin, '/settings/activity', { 'GET /admin/events': { total: 2, rows } })
    expect(await screen.findByText('Password changed', { selector: 'strong' })).toBeTruthy()
    expect(new URL(callsTo(f, 'GET /admin/events')[0].url).searchParams.get('exclude')).toBe('sign_in.ok')
    expect(screen.getByText(/1–2 of 2 · sign-ins left out/)).toBeTruthy()
    expect(screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual(['12 Dec 2026', '11 Dec 2026'])
    fireEvent.click(screen.getByRole('checkbox', { name: 'Include sign-ins' }))
    await waitFor(() => expect(callsTo(f, 'GET /admin/events')).toHaveLength(2))
    expect(new URL(callsTo(f, 'GET /admin/events')[1].url).searchParams.has('exclude')).toBe(false)
  })

  it('does not leave sign-ins out when the admin picks a sign-in action', async () => {
    const f = renderSettings(USERS.admin, '/settings/activity', { 'GET /admin/events': { total: 1, rows: [ev(1, '2026-12-12T09:00:00Z', 'sign_in.ok')] } })
    fireEvent.change(await screen.findByLabelText('What happened'), { target: { value: 'sign_in.ok' } })
    await waitFor(() => expect(callsTo(f, 'GET /admin/events').length).toBeGreaterThan(1))
    const last = new URL(callsTo(f, 'GET /admin/events').at(-1)!.url).searchParams
    expect(last.get('action')).toBe('sign_in.ok')
    expect(last.has('exclude')).toBe(false)
  })
})

describe('Database: maintenance actions', () => {
  const db = { postgres_version: 'PostgreSQL 16.4', database_size_bytes: 1024, tables: [], connections: { total: 1, active: 1, max: 100 }, migrations_applied: [], reader_logins: { public: true }, release: null, engine_cache: {} }
  it('lists the five actions and runs "Remove old log entries" after asking once', async () => {
    const f = renderSettings(USERS.admin, '/settings/database', {
      'GET /admin/database': db,
      'POST /admin/maintenance/prune-log': { done: true, detail: 'Removed 3 log entries older than 180 days and 0 expired sessions.' },
    })
    const list = (await screen.findByText('Remove old log entries')).closest('ul') as HTMLElement
    expect(within(list).getAllByRole('listitem').map((li) => li.querySelector('strong')?.textContent)).toEqual([
      'Reload the calculator data', 'Refresh the landing page figures', 'Remove ended sessions', 'Remove old log entries', 'Update statistics'])
    const row = screen.getByText('Remove old log entries').closest('li') as HTMLElement
    fireEvent.click(within(row).getByRole('button', { name: 'Run' }))
    fireEvent.click(await within(row).findByRole('button', { name: 'Run now' }))
    expect(await screen.findByText('Remove old log entries: done. Removed 3 log entries older than 180 days and 0 expired sessions.')).toBeTruthy()
    expect(callsTo(f, 'POST /admin/maintenance/prune-log')).toHaveLength(1)
  })
})

describe('Sessions: accounts first, guests in one fold, long lists in steps', () => {
  const ses = (i: number, role: string, label: string | null) => ({ id: `s${i}`, user_id: label ? i : null, user_label: label, role, created_at: null, last_seen_at: null, expires_at: null, ip: null, user_agent: null })
  it('shows people with an account, folds guest visits and shows 15 rows at first', async () => {
    const guests = Array.from({ length: 20 }, (_, i) => ses(100 + i, 'guest', null))
    renderSettings(USERS.admin, '/settings/sessions', { 'GET /admin/sessions': [ses(1, 'user', 'Ravi (#5)'), ...guests] })
    expect(await screen.findByText('Ravi (#5)')).toBeTruthy()
    expect(screen.getByText('20 guest visits')).toBeTruthy()
    fireEvent.click(screen.getByText('20 guest visits'))
    expect(document.querySelectorAll('.set-item')).toHaveLength(1 + 15)
    fireEvent.click(screen.getByRole('button', { name: /Show 5 more/ }))
    expect(document.querySelectorAll('.set-item')).toHaveLength(1 + 20)
  })
})

describe('Section list under the top bar', () => {
  it('sticks below the real height of the top bar and its banners', async () => {
    let seen: (() => void) | null = null
    vi.stubGlobal('ResizeObserver', class { constructor(cb: () => void) { seen = cb } observe() {} disconnect() {} })
    const rect = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ height: 93.4 } as DOMRect)
    renderSettings(USERS.user, '/settings/appearance')
    await screen.findByRole('heading', { name: 'Appearance', level: 1 })
    // the shared top bar publishes its height for every sticky side list (components/AppTopBar.tsx)
    const root = document.documentElement
    await waitFor(() => expect(root.style.getPropertyValue('--top-offset')).toBe('94px'))
    rect.mockReturnValue({ height: 140 } as DOMRect)
    act(() => seen?.())
    expect(root.style.getPropertyValue('--top-offset')).toBe('140px')
    rect.mockRestore()
  })
})
