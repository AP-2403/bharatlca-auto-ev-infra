// @vitest-environment jsdom
// Who is signed in, and which screens they may open. The API is a stand-in (src/test/mockApi.ts).
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { CONFIG, mockApi, USERS } from '../test/mockApi'
import { AuthProvider, RequireAuth, safeNext } from './AuthContext'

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

function renderGuarded(me: unknown, role?: 'admin', at = '/db/add?table=vehicle') {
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

  it('treats an unreachable API as signed out', async () => {
    renderGuarded({ network: true })
    expect((await screen.findByTestId('where')).textContent).toMatch(/^\/login\?next=/)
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
