// @vitest-environment jsdom
// Who is signed in, and which screens they may open. The API is a stand-in (src/test/mockApi.ts).
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { api, request } from '../api/client'
import { db } from '../api/db'
import { CONFIG, mockApi, USERS } from '../test/mockApi'
import { AuthProvider } from './AuthContext'
import { useAuth } from './useAuth'
import { loginPath, safeNext, signInReason } from './next'
import { RequireAuth } from './RequireAuth'

describe('safeNext', () => {
  it('keeps addresses inside this app', () => {
    expect(safeNext('/db')).toBe('/db')
    expect(safeNext('/db/t/vehicle?filter=state:eq:KA#x')).toBe('/db/t/vehicle?filter=state:eq:KA#x')
    expect(safeNext('/assess')).toBe('/assess')
  })

  it('sends nothing, empty or relative values to the database', () => {
    expect(safeNext(null)).toBe('/db')
    expect(safeNext('')).toBe('/db')
    expect(safeNext('db')).toBe('/db')
  })

  it('refuses other sites (protocol-relative and absolute addresses)', () => {
    expect(safeNext('//evil.example')).toBe('/db')
    expect(safeNext('///evil.example')).toBe('/db')
    expect(safeNext('https://evil.example/db')).toBe('/db')
    expect(safeNext('http://localhost:5173/db')).toBe('/db')
    expect(safeNext('javascript:alert(1)')).toBe('/db')
  })

  it('never sends a person back to the sign-in page itself', () => {
    expect(safeNext('/login')).toBe('/db')
    expect(safeNext('/login?next=/db')).toBe('/db')
  })

  it('refuses a backslash after the first slash ("/\\evil.example")', () => {
    expect(new URL('/\\evil.example', 'http://localhost/').host).toBe('evil.example') // what a browser does with it
    expect(safeNext('/\\evil.example')).toBe('/db')
  })
  it('refuses a tab between the slashes ("/\\t/evil.example")', () => {
    expect(new URL('/\t/evil.example', 'http://localhost/').host).toBe('evil.example')
    expect(safeNext('/\t/evil.example')).toBe('/db')
  })
})

/** Shows where the router ended up, so a redirect can be checked. */
function Where() {
  const at = useLocation()
  return <p data-testid="where">{at.pathname + at.search}</p>
}

function renderGuarded(me: unknown, role?: 'editor' | 'admin', at = '/db/add?table=vehicle') {
  mockApi({ 'GET /auth/me': me, 'GET /auth/config': CONFIG })
  return render(
    <MemoryRouter initialEntries={[at]}>
      <AuthProvider>
        <Routes>
          <Route path="/db/add" element={<RequireAuth role={role}><h1>Add data</h1></RequireAuth>} />
          <Route path="/login" element={<Where />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('RequireAuth', () => {
  it('says it is checking while the first sign-in check runs', () => {
    renderGuarded({ pending: true })
    expect(screen.getByRole('status').textContent).toMatch(/Checking your sign-in/)
    expect(screen.queryByRole('heading', { name: 'Add data' })).toBeNull()
  })

  it('sends a signed-out visitor to /login, remembering where they were going', async () => {
    renderGuarded({ user: null })
    const where = await screen.findByTestId('where')
    expect(where.textContent).toBe(`/login?${new URLSearchParams({ next: '/db/add?table=vehicle' })}`)
    const next = new URLSearchParams(where.textContent!.split('?')[1]).get('next')
    expect(next).toBe('/db/add?table=vehicle')
    expect(safeNext(next)).toBe('/db/add?table=vehicle')
  })

  it('an unreachable API is not a sign-out: a calm screen with "Try again", never the sign-in form', async () => {
    let up = false
    mockApi({ 'GET /auth/me': () => (up ? { user: USERS.user } : { network: true }), 'GET /auth/config': CONFIG })
    render(
      <MemoryRouter initialEntries={['/db/add?table=vehicle']}>
        <AuthProvider>
          <Routes>
            <Route path="/db/add" element={<RequireAuth><h1>Add data</h1></RequireAuth>} />
            <Route path="/login" element={<Where />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'We cannot reach the server right now' })).toBeTruthy()
    expect(screen.queryByTestId('where')).toBeNull()               // not sent to sign in
    await waitFor(() => expect(document.title).toBe('Cannot reach the server · BharatLCA'))   // set just after the screen shows
    up = true
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Add data' })).toBeTruthy()
  })

  it('a server error (5xx) from the sign-in check is treated the same way', async () => {
    renderGuarded({ status: 503, body: { detail: 'The database is not available right now.' } })
    expect(await screen.findByRole('heading', { name: 'We cannot reach the server right now' })).toBeTruthy()
    expect(screen.queryByTestId('where')).toBeNull()
  })

  it('lets a guest into a read page', async () => {
    renderGuarded({ user: USERS.guest })
    expect(await screen.findByRole('heading', { name: 'Add data' })).toBeTruthy()
  })

  it('shows "Admins only" to a guest on an admin page', async () => {
    renderGuarded({ user: USERS.guest }, 'admin')
    expect(await screen.findByRole('heading', { name: 'Admins only' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Add data' })).toBeNull()
    expect(screen.queryByTestId('where')).toBeNull() // no redirect: they are signed in
  })

  it('shows "Admins only" to a read-only account on an admin page', async () => {
    renderGuarded({ user: USERS.user }, 'admin')
    expect(await screen.findByRole('heading', { name: 'Admins only' })).toBeTruthy()
  })

  it('lets an admin in', async () => {
    renderGuarded({ user: USERS.admin }, 'admin')
    expect(await screen.findByRole('heading', { name: 'Add data' })).toBeTruthy()
    expect(screen.queryByText('Admins only')).toBeNull()
  })
})

describe('RequireAuth role="editor" (adding data)', () => {
  it.each([['an editor', USERS.editor], ['an admin', USERS.admin]] as const)('lets %s in', async (_w, user) => {
    renderGuarded({ user }, 'editor')
    expect(await screen.findByRole('heading', { name: 'Add data' })).toBeTruthy()
  })

  it.each([['a read-only account', USERS.user], ['a guest', USERS.guest]] as const)('tells %s plainly that it needs read & write access', async (_w, user) => {
    renderGuarded({ user }, 'editor')
    expect(await screen.findByRole('heading', { name: 'Read & write access needed' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Add data' })).toBeNull()
  })

  it('keeps admin pages from an editor', async () => {
    renderGuarded({ user: USERS.editor }, 'admin')
    expect(await screen.findByRole('heading', { name: 'Admins only' })).toBeTruthy()
  })
})

describe('loginPath and signInReason', () => {
  it('builds the sign-in address with where to come back to, and the reason when there is one', () => {
    expect(loginPath('/db/t/vehicle?q=car')).toBe('/login?next=%2Fdb%2Ft%2Fvehicle%3Fq%3Dcar')
    expect(loginPath('/db', 'ended')).toBe('/login?next=%2Fdb&reason=ended')
    expect(loginPath('/settings/users', 'denied')).toBe('/login?next=%2Fsettings%2Fusers&reason=denied')
  })

  it('reads only the two known reasons', () => {
    expect(signInReason('ended')).toBe('ended')
    expect(signInReason('denied')).toBe('denied')
    expect(signInReason('hacked')).toBeNull()
    expect(signInReason(null)).toBeNull()
  })
})

describe('safeNext for the main home page', () => {
  it('lets the landing page ask to come back to itself', () => {
    expect(safeNext('/')).toBe('/')
  })
})

/** A data page with buttons that make calls the test answers with 401. */
function DataPage() {
  const { user } = useAuth()
  return (
    <>
      <h1>Vehicles</h1>
      <p data-testid="who">{user?.name}</p>
      <button type="button" onClick={() => { db.rows('vehicle', { limit: 5 }).catch(() => {}) }}>Load rows</button>
      <button type="button" onClick={() => { db.query('select 1', 10).catch(() => {}) }}>Run query</button>
      <button type="button" onClick={() => { request('/auth/login', { method: 'POST', body: '{}' }).catch(() => {}) }}>Wrong password</button>
      <button type="button" onClick={() => { api.release({}).catch(() => {}) }}>Not allowed</button>
    </>
  )
}

function renderData(user: unknown) {
  const signIn = { detail: 'Sign in to see the data. A guest sign-in is enough to read.' }
  const f = mockApi({
    'GET /auth/me': { user }, 'GET /auth/config': CONFIG,
    'GET /db/tables/vehicle/rows': { status: 401, body: signIn },
    'POST /db/query': { status: 401, body: signIn },
    'POST /auth/login': { status: 401, body: { detail: 'Wrong email or password.' } },
    'POST /releases': { status: 403, body: { detail: 'Admins only' } },
  })
  render(
    <MemoryRouter initialEntries={['/db/t/vehicle?q=car']}>
      <AuthProvider>
        <Routes>
          <Route path="/db/t/vehicle" element={<RequireAuth><DataPage /></RequireAuth>} />
          <Route path="/login" element={<Where />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
  return f
}

describe('a session that ends while a page is open', () => {
  it.each([['a table read', 'Load rows'], ['a query', 'Run query']])('%s answered 401: the user is cleared and sent to /login?next=<this page>', async (_what, button) => {
    renderData(USERS.user)
    expect(await screen.findByRole('heading', { name: 'Vehicles' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: button }))
    const where = await screen.findByTestId('where')
    // back to this page afterwards, and the sign-in page is told why (it shows a calm note)
    expect(where.textContent).toBe(loginPath('/db/t/vehicle?q=car', 'ended'))
    expect(screen.queryByRole('heading', { name: 'Vehicles' })).toBeNull()
  })

  it('a 401 from /auth/* (a wrong password) does not sign anyone out', async () => {
    const f = renderData(USERS.guest)
    await screen.findByRole('heading', { name: 'Vehicles' })
    fireEvent.click(screen.getByRole('button', { name: 'Wrong password' }))
    await new Promise((r) => setTimeout(r, 30))
    expect(f.mock.calls.some(([u]) => String(u).endsWith('/auth/login'))).toBe(true)
    expect(screen.getByRole('heading', { name: 'Vehicles' })).toBeTruthy()
    expect(screen.getByTestId('who').textContent).toBe('Guest')
    expect(screen.queryByTestId('where')).toBeNull()
  })

  it('a 403 (signed in, but not allowed) does not sign anyone out', async () => {
    renderData(USERS.user)
    await screen.findByRole('heading', { name: 'Vehicles' })
    fireEvent.click(screen.getByRole('button', { name: 'Not allowed' }))
    await new Promise((r) => setTimeout(r, 30))
    expect(screen.getByRole('heading', { name: 'Vehicles' })).toBeTruthy()
    expect(screen.queryByTestId('where')).toBeNull()
  })
})
