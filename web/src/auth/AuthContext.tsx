// Who is signed in, for the whole app. The session itself is an HttpOnly cookie the API sets (api/auth.py): the
// browser keeps it, this file never sees it. Roles: guest and user read; admin also writes.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { API_BASE, onSessionEnded, request, type Schemas } from '../api/client'

export type AuthUser = Schemas['AuthUser']
type Config = { google_client_id: string | null; guest: boolean; sign_up: boolean; password_min: number }
type Session = { user: AuthUser | null }

type Auth = {
  user: AuthUser | null
  /** the first check is still running */
  loading: boolean
  config: Config | null
  signIn: (email: string, password: string) => Promise<AuthUser>
  signUp: (email: string, password: string, name: string) => Promise<AuthUser>
  google: (credential: string) => Promise<AuthUser>
  guest: () => Promise<AuthUser>
  signOut: () => Promise<void>
}

const Ctx = createContext<Auth | null>(null)
const post = (path: string, body?: unknown) =>
  request<Session>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [config, setConfig] = useState<Config | null>(null)
  useEffect(() => {
    let live = true
    request<Session>('/auth/me').then((s) => { if (live) setUser(s.user) }).catch(() => { /* API down: signed out */ })
      .finally(() => { if (live) setLoading(false) })
    request<Config>('/auth/config').then((c) => { if (live) setConfig(c) }).catch(() => {})
    return () => { live = false }
  }, [])
  // a data call answered 401: the session has ended, so forget the user and let RequireAuth send them to /login
  useEffect(() => onSessionEnded(() => setUser(null)), [])
  const take = useCallback((s: Session) => { setUser(s.user); return s.user! }, [])
  const value = useMemo<Auth>(() => ({
    user, loading, config,
    signIn: (email, password) => post('/auth/login', { email, password }).then(take),
    signUp: (email, password, name) => post('/auth/register', { email, password, name }).then(take),
    google: (credential) => post('/auth/google', { credential }).then(take),
    guest: () => post('/auth/guest').then(take),
    signOut: async () => {
      await fetch(`${API_BASE}/auth/logout`, { method: 'POST', credentials: 'include' }).catch(() => {})
      setUser(null)
    },
  }), [user, loading, config, take])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth(): Auth {
  const a = useContext(Ctx)
  if (!a) throw new Error('useAuth outside AuthProvider')
  return a
}

/** Screens behind a sign-in (a guest is enough). Anyone else goes to /login and comes back here afterwards. */
export function RequireAuth({ children, role }: { children: ReactNode; role?: 'admin' }) {
  const { user, loading } = useAuth()
  const where = useLocation()
  if (loading) return <div className="auth-wait" role="status">Checking your sign-in…</div>
  if (!user) return <Navigate to={`/login?${new URLSearchParams({ next: where.pathname + where.search })}`} replace />
  if (role === 'admin' && user.role !== 'admin') return <NotAllowed />
  return <>{children}</>
}

function NotAllowed() {
  return (
    <section className="auth-denied">
      <h1>Admins only</h1>
      <p>Your account can read everything, but this page makes changes, so it needs an admin account.</p>
    </section>
  )
}

/** Where to go after signing in: only addresses inside this app, never another site. */
export function safeNext(next: string | null): string {
  // browsers drop tabs and newlines in an address and read "/\" like "//", so either would lead to another site
  const n = next?.replace(/[\t\n\r]/g, '') ?? ''
  return n.startsWith('/') && !/^\/[/\\]/.test(n) && !n.startsWith('/login') ? n : '/db'
}
