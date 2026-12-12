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
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy()
    expect(document.title).toBe('Sign in · BharatLCA')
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
    expect(screen.getByRole('heading', { name: 'Welcome back' })).toBeTruthy()
    expect(screen.queryByLabelText('Name')).toBeNull()
  })

  it('opens in account creation with ?mode=up', async () => {
    renderLogin('/login?mode=up')
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeTruthy()
  })

  it('shows and hides the password', async () => {
    renderLogin()
    await screen.findByRole('heading', { name: 'Welcome back' })
    expect(password().type).toBe('password')
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(password().type).toBe('text')
    fireEvent.click(screen.getByRole('button', { name: 'Hide password' }))
    expect(password().type).toBe('password')
  })

  it('signs in with the trimmed email and goes where the visitor was heading', async () => {
    const f = renderLogin(undefined, { 'POST /auth/login': { user: USERS.admin } })
    await screen.findByRole('heading', { name: 'Welcome back' })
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
    await screen.findByRole('heading', { name: 'Welcome back' })
    type(email(), 'admin@example.org')
    type(password(), 'wrong')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByRole('alert')).textContent).toBe('Wrong email or password.')
    expect(screen.queryByTestId('where')).toBeNull()
    expect(submitButton('Sign in').disabled).toBe(false) // can try again
  })

  it('clears the error when switching mode', async () => {
    renderLogin(undefined, { 'POST /auth/login': { status: 401, body: { detail: 'Wrong email or password.' } } })
    await screen.findByRole('heading', { name: 'Welcome back' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    await screen.findByRole('alert')
    fireEvent.click(screen.getByRole('button', { name: 'Create an account' }))
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('says the server cannot be reached when the request fails outright', async () => {
    renderLogin(undefined, { 'POST /auth/login': { network: true } })
    await screen.findByRole('heading', { name: 'Welcome back' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByRole('alert')).textContent).toMatch(/Cannot reach the server/)
  })

  it('continues as a guest', async () => {
    const f = renderLogin(undefined, { 'POST /auth/guest': { user: USERS.guest } })
    fireEvent.click(await screen.findByRole('button', { name: /Continue as guest/ }))
    expect((await screen.findByTestId('where')).textContent).toBe('/db/t/vehicle')
    expect(callsTo(f, 'POST /auth/guest')).toHaveLength(1)
  })

  it('hides the guest button when the server turns guests off', async () => {
    renderLogin(undefined, { 'GET /auth/config': { ...CONFIG, guest: false } })
    await waitFor(() => expect(screen.queryByRole('button', { name: /Continue as guest/ })).toBeNull())
    expect(screen.getByRole('heading', { name: 'Welcome back' })).toBeTruthy()
  })

  it('shows a plain, disabled Google button when Google is not set up', async () => {
    renderLogin()
    const g = await screen.findByRole('button', { name: /Continue with Google/ }) as HTMLButtonElement
    expect(g.disabled).toBe(true)
    expect(g.textContent).toMatch(/not set up yet/)
    expect(document.querySelector('script[src*="accounts.google.com"]')).toBeNull()
  })

  it('ignores a next that points to another site', async () => {
    renderLogin('/login?next=%2F%2Fevil.example', { 'POST /auth/login': { user: USERS.user } })
    await screen.findByRole('heading', { name: 'Welcome back' })
    type(email(), 'a@example.org')
    type(password(), 'x')
    fireEvent.click(submitButton('Sign in'))
    expect((await screen.findByTestId('where')).textContent).toBe('/db')
  })

  it('lands on /db after signing in with a next of "/\\evil.example"', async () => {
    renderLogin(`/login?next=${encodeURIComponent('/\\evil.example')}`, { 'POST /auth/login': { user: USERS.user } })
    await screen.findByRole('heading', { name: 'Welcome back' })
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

  it('"Use a different account" signs out (with the cookie) and shows the form', async () => {
    const f = renderLogin(undefined, { 'GET /auth/me': { user: USERS.admin }, 'POST /auth/logout': { user: null } })
    await screen.findByRole('heading', { name: 'You are signed in as Asha Admin' })
    fireEvent.click(screen.getByRole('button', { name: 'Use a different account' }))
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy()
    expect(screen.getByLabelText('Email')).toBeTruthy()
    expect(screen.queryByText('Full access (admin)')).toBeNull()
    const out = callsTo(f, 'POST /auth/logout')
    expect(out).toHaveLength(1)
    expect(out[0].init?.credentials).toBe('include')
    expect(screen.queryByTestId('where')).toBeNull() // stays on the sign-in page
  })
})
