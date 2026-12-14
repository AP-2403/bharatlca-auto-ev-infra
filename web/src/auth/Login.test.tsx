// @vitest-environment jsdom
// The sign-in page (/login): the two modes, when the button may be pressed, guest access, and errors.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { type Routes as ApiRoutes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import { AuthProvider } from './AuthContext'
import Login from './Login'

function Where() {
  const at = useLocation()
  return <p data-testid="where">{at.pathname + at.search}</p>
}

function renderLogin(at = '/login?next=%2Fdb%2Ft%2Fvehicle', api: ApiRoutes = {}) {
  const f = mockApi({ 'GET /auth/me': { user: null }, 'GET /auth/config': CONFIG, ...api })
  render(
    <MemoryRouter initialEntries={[at]}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
  return f
}

const email = () => screen.getByLabelText('Email') as HTMLInputElement
const password = () => document.querySelector<HTMLInputElement>('.lg-pass input')!
const type = (el: HTMLInputElement, value: string) => fireEvent.change(el, { target: { value } })
const submitButton = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement

describe('Login', () => {
  it('opens in sign-in mode with the button off until email and password are filled', async () => {
    renderLogin()
    expect(await screen.findByRole('heading', { name: 'Welcome' })).toBeTruthy()
    await waitFor(() => expect(document.title).toBe('Sign in · BharatLCA'))
    expect(submitButton('Sign in').disabled).toBe(true)
    type(email(), 'reader@example.org')
    expect(submitButton('Sign in').disabled).toBe(true)
    type(password(), 'x')
    expect(submitButton('Sign in').disabled).toBe(false)
    type(email(), '')
    expect(submitButton('Sign in').disabled).toBe(true)
  })

  it('switches to account creation and back; a new password needs the minimum length', async () => {
    renderLogin()
    fireEvent.click(await screen.findByRole('button', { name: 'Create an account' }))
    expect(screen.getByRole('heading', { name: 'Create your account' })).toBeTruthy()
    expect(screen.getByLabelText('Name')).toBeTruthy()
    type(email(), 'new@example.org')
    type(password(), '1234567')
    expect(submitButton('Create account').disabled).toBe(true)
    type(password(), '12345678')
    expect(submitButton('Create account').disabled).toBe(false)
    expect(password().getAttribute('autocomplete')).toBe('new-password')

    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(screen.getByRole('heading', { name: 'Welcome' })).toBeTruthy()
    expect(screen.queryByLabelText('Name')).toBeNull()
  })

  it('opens in account creation with ?mode=up', async () => {
    renderLogin('/login?mode=up')
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeTruthy()
  })

  it('shows and hides the password', async () => {
    renderLogin()
    await screen.findByRole('heading', { name: 'Welcome' })
    expect(password().type).toBe('password')
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(password().type).toBe('text')
    fireEvent.click(screen.getByRole('button', { name: 'Hide password' }))
    expect(password().type).toBe('password')
  })

  it('signs in with the trimmed email and goes where the visitor was heading', async () => {
    const f = renderLogin(undefined, { 'POST /auth/login': { user: USERS.admin } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), '  admin@example.org ')
    type(password(), 'secret-pass')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByTestId('where')).textContent).toBe('/db/t/vehicle')
    expect(callsTo(f, 'POST /auth/login')[0].body).toEqual({ email: 'admin@example.org', password: 'secret-pass' })
  })

  it('creates an account with name, email and password', async () => {
    const f = renderLogin('/login?mode=up', { 'POST /auth/register': { user: USERS.user } })
    await screen.findByRole('heading', { name: 'Create your account' })
    type(screen.getByLabelText('Name') as HTMLInputElement, ' Riya ')
    type(email(), 'reader@example.org')
    type(password(), 'long-enough')
    fireEvent.click(submitButton('Create account'))
    expect((await screen.findByTestId('where')).textContent).toBe('/db')
    expect(callsTo(f, 'POST /auth/register')[0].body).toEqual({ email: 'reader@example.org', password: 'long-enough', name: 'Riya' })
  })

  it('shows the server message on a 401 and stays on the page', async () => {
    renderLogin(undefined, { 'POST /auth/login': { status: 401, body: { detail: 'Wrong email or password.' } } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'admin@example.org')
    type(password(), 'wrong')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByRole('alert')).textContent).toBe('Wrong email or password.')
    expect(screen.queryByTestId('where')).toBeNull()
    expect(submitButton('Sign in').disabled).toBe(false) // can try again
  })

  it('clears the error when switching mode', async () => {
    renderLogin(undefined, { 'POST /auth/login': { status: 401, body: { detail: 'Wrong email or password.' } } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    await screen.findByRole('alert')
    fireEvent.click(screen.getByRole('button', { name: 'Create an account' }))
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('says the server cannot be reached, in plain words, when the request fails outright', async () => {
    renderLogin(undefined, { 'POST /auth/login': { network: true } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    const note = (await screen.findByRole('alert')).textContent ?? ''
    expect(note).toMatch(/Cannot reach the server/)
    expect(note).not.toMatch(/API/)
  })

  it('an email that already has an account says so and offers to sign in instead, keeping the email', async () => {
    renderLogin('/login?mode=up', { 'POST /auth/register': { status: 409, body: { detail: 'An account with this email already exists.', code: 'duplicate' } } })
    await screen.findByRole('heading', { name: 'Create your account' })
    type(email(), 'taken@example.org')
    type(password(), 'long-enough')
    fireEvent.click(submitButton('Create account'))
    expect((await screen.findByRole('alert')).textContent).toBe('An account with this email already exists.')
    fireEvent.click(screen.getByRole('button', { name: 'Sign in instead' }))
    expect(screen.getByRole('heading', { name: 'Welcome' })).toBeTruthy()
    expect(email().value).toBe('taken@example.org')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('the button says what it is doing while it works', async () => {
    renderLogin(undefined, { 'POST /auth/login': { pending: true } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    expect(await screen.findByRole('button', { name: /Signing in…/ })).toBeTruthy()
    expect(screen.queryByText('One moment…')).toBeNull()
  })

  it('continues as a guest', async () => {
    const f = renderLogin(undefined, { 'POST /auth/guest': { user: USERS.guest } })
    fireEvent.click(await screen.findByRole('button', { name: /Continue as a guest/ }))
    expect((await screen.findByTestId('where')).textContent).toBe('/db/t/vehicle')
    expect(callsTo(f, 'POST /auth/guest')).toHaveLength(1)
  })

  it('hides the guest button when the server turns guests off', async () => {
    renderLogin(undefined, { 'GET /auth/config': { ...CONFIG, guest: false } })
    await waitFor(() => expect(screen.queryByRole('button', { name: /Continue as a guest/ })).toBeNull())
    expect(screen.getByRole('heading', { name: 'Welcome' })).toBeTruthy()
  })

  it('shows no Google button at all when Google is not set up', async () => {
    renderLogin()
    await screen.findByRole('heading', { name: 'Welcome' })
    expect(screen.queryByRole('button', { name: /Google/ })).toBeNull()
    expect(screen.queryByText(/or with email/)).toBeNull()
    expect(document.querySelector('script[src*="accounts.google.com"]')).toBeNull()
  })

  it('when new accounts are switched off, no create-account link: it says accounts are by invitation', async () => {
    renderLogin('/login?mode=up', { 'GET /auth/config': { ...CONFIG, sign_up: false } })
    expect(await screen.findByRole('heading', { name: 'Welcome' })).toBeTruthy() // ?mode=up is ignored
    expect(screen.queryByRole('button', { name: 'Create an account' })).toBeNull()
    expect(screen.getByText(/New accounts are by invitation/)).toBeTruthy()
  })

  it('explains what to do when the password is forgotten', async () => {
    renderLogin()
    await screen.findByRole('heading', { name: 'Welcome' })
    const fold = screen.getByText('Forgot your password?').closest('details')!
    expect(fold.textContent).toMatch(/An admin can set a new one for you/)
  })

  it('shows what each kind of access means on every screen size, in the words of the roles table', async () => {
    renderLogin()
    await screen.findByRole('heading', { name: 'Welcome' })
    for (const name of ['Guest', 'Read-only', 'Read & write', 'Admin']) expect(screen.getAllByText(name).length).toBe(1) // folded under the card
    expect(screen.getByText('What can I do with each kind of access?')).toBeTruthy()
  })

  it('carries only the name and logo, no site menu, and its typed line has a plain name for screen readers', async () => {
    renderLogin()
    await screen.findByRole('heading', { name: 'Welcome' })
    expect(screen.queryByRole('navigation')).toBeNull()
    expect(screen.getByRole('link', { name: 'BharatLCA: home page' }).getAttribute('href')).toBe('/')
    expect(screen.getByRole('heading', { name: 'Every number, traced to its source.', level: 2 })).toBeTruthy()
  })

  it('uses the role names of the roles table: no "Editor" level on the page', async () => {
    renderLogin()
    await screen.findByRole('heading', { name: 'Welcome' })
    expect(screen.queryByText('Editor')).toBeNull()
  })

  it('with the server unreachable: a calm note and a retry, not a plain sign-in', async () => {
    renderLogin(undefined, { 'GET /auth/me': { network: true } })
    expect(await screen.findByText('We cannot reach the server right now.')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'try again now' })).toBeTruthy()
  })

  it('says why the person is here: session ended, or more access needed', async () => {
    renderLogin('/login?next=%2Fdb&reason=ended')
    expect(await screen.findByText(/Your session has ended/)).toBeTruthy()
  })

  it('ignores a next that points to another site', async () => {
    renderLogin('/login?next=%2F%2Fevil.example', { 'POST /auth/login': { user: USERS.user } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByTestId('where')).textContent).toBe('/db')
  })

  it('lands on /db after signing in with a next of "/\\evil.example"', async () => {
    renderLogin(`/login?next=${encodeURIComponent('/\\evil.example')}`, { 'POST /auth/login': { user: USERS.user } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByTestId('where', {}, { timeout: 1500 })).textContent).toBe('/db')
  })

  it.each([
    ['guest', USERS.guest, 'Guest', 'Guest · read-only access'],
    ['read-only account', USERS.user, 'Riya Reader', 'Read-only access'],
    ['admin', USERS.admin, 'Asha Admin', 'Full access (admin)'],
  ] as const)('tells a signed-in %s who they are and what they may do, and continues to next', async (_who, user, name, access) => {
    renderLogin(undefined, { 'GET /auth/me': { user } })
    expect(await screen.findByRole('heading', { name: `You are signed in as ${name}` })).toBeTruthy()
    expect(screen.getByText(access)).toBeTruthy()
    if (user.email) expect(screen.getByText(user.email)).toBeTruthy()
    expect(screen.queryByLabelText('Email')).toBeNull() // no form while signed in
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/db/t/vehicle')
  })

  it('"Continue" from the landing page\'s Try database goes to the database home', async () => {
    renderLogin('/login?next=%2Fdb', { 'GET /auth/me': { user: USERS.guest } })
    fireEvent.click(await screen.findByRole('button', { name: 'Continue' }))
    expect((await screen.findByTestId('where')).textContent).toBe('/db')
  })

  it('a guest sent to create an account gets the sign-up form, not the "already signed in" card', async () => {
    renderLogin('/login?mode=up', { 'GET /auth/me': { user: USERS.guest } })
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'You are signed in as Guest' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Continue as a guest/ })).toBeNull() // already one
  })

  it('a guest refused a page sees why, signs in with an account and goes back to that page', async () => {
    const f = renderLogin('/login?next=%2Fsettings%2Fusers&reason=denied',
      { 'GET /auth/me': { user: USERS.guest }, 'POST /auth/login': { user: USERS.admin } })
    expect(await screen.findByRole('heading', { name: 'Welcome' })).toBeTruthy()
    expect(screen.getByText(/needs an account with more access/)).toBeTruthy()
    type(email(), 'admin@example.org')
    type(password(), 'a-password')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByTestId('where')).textContent).toBe('/settings/users')
    expect(callsTo(f, 'POST /auth/login')).toHaveLength(1)
  })

  it('"Use a different account" signs out (with the cookie) and shows the form', async () => {
    const f = renderLogin(undefined, { 'GET /auth/me': { user: USERS.admin }, 'POST /auth/logout': { user: null } })
    await screen.findByRole('heading', { name: 'You are signed in as Asha Admin' })
    fireEvent.click(screen.getByRole('button', { name: 'Use a different account' }))
    expect(await screen.findByRole('heading', { name: 'Welcome' })).toBeTruthy()
    expect(screen.getByLabelText('Email')).toBeTruthy()
    expect(screen.queryByText('Full access (admin)')).toBeNull()
    const out = callsTo(f, 'POST /auth/logout')
    expect(out).toHaveLength(1)
    expect(out[0].init?.credentials).toBe('include')
    expect(screen.queryByTestId('where')).toBeNull() // stays on the sign-in page
  })

  it('goes to the account\'s own start page after signing in when no page asked', async () => {
    renderLogin('/login', { 'POST /auth/login': { user: { ...USERS.user, prefs: { start_page: '/db/query' } } } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'reader@example.org')
    type(password(), 'a-password')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByTestId('where')).textContent).toBe('/db/query')
  })

  it('a page that asked (?next=) wins over the start page', async () => {
    renderLogin('/login?next=%2Fdb%2Ft%2Fvehicle', { 'POST /auth/login': { user: { ...USERS.user, prefs: { start_page: '/db/query' } } } })
    await screen.findByRole('heading', { name: 'Welcome' })
    type(email(), 'reader@example.org')
    type(password(), 'a-password')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByTestId('where')).textContent).toBe('/db/t/vehicle')
  })
})
