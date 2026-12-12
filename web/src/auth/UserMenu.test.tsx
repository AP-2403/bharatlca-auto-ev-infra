// @vitest-environment jsdom
// The account button, top right: role label, the small panel it opens, and signing out.
import { within, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import { AuthProvider } from './AuthContext'
import UserMenu from './UserMenu'

function Where() {
  const at = useLocation()
  return <p data-testid="where">{at.pathname + at.search}</p>
}

function renderMenu(user: unknown) {
  const f = mockApi({ 'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'POST /auth/logout': { user: null } })
  const view = render(
    <MemoryRouter initialEntries={['/db']}>
      <AuthProvider>
        <Routes>
          <Route path="/db" element={<UserMenu />} />
          <Route path="/login" element={<Where />} />
          <Route path="/settings/*" element={<Where />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
  return { f, view }
}

const button = () => screen.findByRole('button', { expanded: false })

describe('UserMenu', () => {
  it('shows nothing when nobody is signed in', async () => {
    const { f, view } = renderMenu(null)
    await waitFor(() => expect(callsTo(f, 'GET /auth/me')).toHaveLength(1))
    await waitFor(() => expect(view.container.querySelector('.um')).toBeNull())
    expect(screen.queryByRole('button')).toBeNull()
  })

  it.each([
    ['guest', USERS.guest, 'Guest · read-only access', 'G', /browsing as a guest/],
    ['user', USERS.user, 'Read-only access', 'R', /Adding data needs read & write access/],
    ['editor', USERS.editor, 'Read & write access', 'E', /add data. An admin reviews/],
    ['admin', USERS.admin, 'Full access (admin)', 'A', /review and publish it/],
  ] as const)('labels a %s plainly', async (_role, user, tag, initial, text) => {
    renderMenu(user)
    const btn = await button()
    // the button shows the initial and the name; the access line is inside the menu
    expect(btn.textContent).toBe(initial + (user.role === 'guest' ? 'Guest' : user.name))
    expect(btn.getAttribute('aria-haspopup')).toBe('true')
    fireEvent.click(btn)
    const panel = screen.getByRole('dialog', { name: 'Your account' })
    expect(btn.getAttribute('aria-expanded')).toBe('true')
    expect(panel.textContent).toMatch(text)
    expect(within(panel).getByText(tag)).toBeTruthy()
    expect(panel.textContent).toContain(user.role === 'guest' ? 'Guest' : user.name)
    if (user.email) expect(panel.textContent).toContain(user.email)
  })

  it('offers a guest a way to create an account', async () => {
    renderMenu(USERS.guest)
    fireEvent.click(await button())
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/login?mode=up')
  })

  it('does not offer account creation to an account holder', async () => {
    renderMenu(USERS.admin)
    fireEvent.click(await button())
    expect(screen.queryByRole('button', { name: 'Create account' })).toBeNull()
  })

  it('closes with Escape and with a click outside', async () => {
    renderMenu(USERS.user)
    const btn = await button()
    fireEvent.click(btn)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(btn)
    fireEvent.pointerDown(screen.getByRole('dialog'))
    expect(screen.queryByRole('dialog')).not.toBeNull() // inside: stays open
    fireEvent.pointerDown(document.body)
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('signs out: tells the API (with the cookie), forgets the user and goes to /login', async () => {
    const { f } = renderMenu(USERS.admin)
    fireEvent.click(await button())
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Sign out' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/login')
    const [out] = callsTo(f, 'POST /auth/logout')
    expect(out.init?.credentials).toBe('include')
  })

  it('still signs out locally when the API cannot be reached', async () => {
    const f = mockApi({ 'GET /auth/me': { user: USERS.admin }, 'GET /auth/config': CONFIG, 'POST /auth/logout': { network: true } })
    render(
      <MemoryRouter initialEntries={['/db']}>
        <AuthProvider>
          <Routes>
            <Route path="/db" element={<UserMenu />} />
            <Route path="/login" element={<><UserMenu /><Where /></>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    )
    fireEvent.click(await button())
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Sign out' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/login')
    expect(callsTo(f, 'POST /auth/logout')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: /Full access/ })).toBeNull() // the user is gone from the app
  })

  it('has a visible "Sign out" next to the account button that signs out without opening the menu', async () => {
    const { f } = renderMenu(USERS.guest)
    await button()
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/login')
    expect(callsTo(f, 'POST /auth/logout')).toHaveLength(1)
  })

  it.each([['guest', USERS.guest], ['user', USERS.user], ['editor', USERS.editor]] as const)('offers a %s Settings but not Administration', async (_r, user) => {
    renderMenu(user)
    fireEvent.click(await button())
    expect(screen.queryByRole('button', { name: 'Administration' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/settings')
  })

  it('offers an admin Administration, which opens the users section', async () => {
    renderMenu(USERS.admin)
    fireEvent.click(await button())
    fireEvent.click(screen.getByRole('button', { name: 'Administration' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/settings/users')
  })
})
