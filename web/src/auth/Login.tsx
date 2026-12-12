// Sign-in page (/login): email and password, Google, or continue as a guest. Afterwards the visitor goes back to
// where they were heading (?next=), or to the database.
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import AccessBadge from './AccessBadge'
import { displayName } from './access'
import { safeNext, useAuth } from './AuthContext'
import './login.css'

type Mode = 'in' | 'up'

export default function Login() {
  const { user, loading, config, signIn, signUp, guest, google, signOut } = useAuth()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const go = useNavigate()
  const [mode, setMode] = useState<Mode>(params.get('mode') === 'up' ? 'up' : 'in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState<'' | 'form' | 'guest' | 'google'>('')
  const [error, setError] = useState('')

  useEffect(() => { document.title = 'Sign in · BharatLCA' }, [])

  const run = async (kind: 'form' | 'guest' | 'google', fn: () => Promise<unknown>) => {
    setBusy(kind)
    setError('')
    try {
      await fn()
      go(next, { replace: true })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Cannot reach the server. Check that the API is running.')
    } finally {
      setBusy('')
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    void run('form', () => (mode === 'in' ? signIn(email.trim(), password) : signUp(email.trim(), password, name.trim())))
  }
  const min = config?.password_min ?? 8

  return (
    <div className="lg">
      <div className="lg-bg" aria-hidden="true"><span /><span /><span /></div>
      <header className="lg-top">
        <Link to="/" className="lg-brand"><span className="mark" aria-hidden="true" />BharatLCA</Link>
        <Link to="/" className="lg-back">← Back to home</Link>
      </header>

      <main className="lg-main">
        <section className="lg-pitch" aria-hidden="true">
          <h2>Every number, traced to its source.</h2>
          <p>Sign in to browse the database, run queries and use the vehicle calculator.</p>
          <ul>
            <li><b>Guest</b><span>Look around without an account. Read-only.</span></li>
            <li><b>Account</b><span>Keeps your place. Read-only.</span></li>
            <li><b>Admin</b><span>Reviews and changes the data.</span></li>
          </ul>
        </section>

        <section className="lg-card" aria-labelledby="lg-title">
          {/* already signed in (a guest too): say who, and what they may do, before going on. Not while a
              sign-in from this form is finishing: that one moves on by itself. */}
          {user && !loading && !busy ? (
            <div className="lg-already">
              <h1 id="lg-title">You are signed in as {displayName(user)}</h1>
              {user.email && <p className="lg-mail">{user.email}</p>}
              <AccessBadge role={user.role} className="lg-badge" />
              <button type="button" className="lg-primary" onClick={() => go(next, { replace: true })}>Continue</button>
              <button type="button" className="lg-other" onClick={() => { void signOut(); setError(''); setPassword('') }}>Use a different account</button>
            </div>
          ) : (
            <>
              <h1 id="lg-title">{mode === 'in' ? 'Welcome back' : 'Create your account'}</h1>
              <p className="lg-sub">{mode === 'in' ? 'Sign in to continue to the database.' : 'Free, and read-only: an admin makes the changes.'}</p>

              <GoogleButton clientId={config?.google_client_id ?? null} disabled={!!busy}
                onCredential={(c) => void run('google', () => google(c))} />

              <div className="lg-or"><span>or with email</span></div>

              <form onSubmit={submit} noValidate>
                {mode === 'up' && (
                  <label>Name
                    <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" placeholder="How we should call you" maxLength={80} />
                  </label>
                )}
                <label>Email
                  <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required placeholder="you@example.org" autoFocus />
                </label>
                <label>Password
                  <span className="lg-pass">
                    <input type={show ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} required minLength={min}
                      autoComplete={mode === 'in' ? 'current-password' : 'new-password'} placeholder={mode === 'up' ? `At least ${min} characters` : ''} />
                    <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? 'Hide password' : 'Show password'}>{show ? 'Hide' : 'Show'}</button>
                  </span>
                </label>
                {error && <p className="lg-error" role="alert">{error}</p>}
                <button type="submit" className="lg-primary" disabled={!!busy || !email || password.length < (mode === 'up' ? min : 1)}>
                  {busy === 'form' ? 'One moment…' : mode === 'in' ? 'Sign in' : 'Create account'}
                </button>
              </form>

              <p className="lg-switch">
                {mode === 'in' ? <>New here? <button type="button" onClick={() => { setMode('up'); setError('') }}>Create an account</button></>
                  : <>Have an account? <button type="button" onClick={() => { setMode('in'); setError('') }}>Sign in</button></>}
              </p>

              {config?.guest !== false && (
                <button type="button" className="lg-guest" disabled={!!busy} onClick={() => void run('guest', guest)}>
                  {busy === 'guest' ? 'One moment…' : 'Continue as guest'}
                  <small>Look around without an account</small>
                </button>
              )}
            </>
          )}
        </section>
      </main>
    </div>
  )
}

// ---------------------------------------------------------------- Google Identity Services
type Gis = {
  accounts: { id: {
    initialize: (o: { client_id: string; callback: (r: { credential: string }) => void; ux_mode?: string }) => void
    renderButton: (el: HTMLElement, o: Record<string, unknown>) => void
  } }
}
declare global { interface Window { google?: Gis } }

let gisLoading: Promise<void> | null = null
function loadGis(): Promise<void> {
  gisLoading ??= new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = 'https://accounts.google.com/gsi/client'
    s.async = true
    s.onload = () => resolve()
    s.onerror = () => { gisLoading = null; reject(new Error('Google script did not load')) }
    document.head.append(s)
  })
  return gisLoading
}

/** Google's own button when the server has a client id; otherwise a plain button that says it is not set up. */
function GoogleButton({ clientId, onCredential, disabled }: { clientId: string | null; onCredential: (c: string) => void; disabled: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const cb = useRef(onCredential)
  useEffect(() => { cb.current = onCredential })
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (!clientId) return
    let live = true
    loadGis().then(() => {
      if (!live || !box.current || !window.google) return
      window.google.accounts.id.initialize({ client_id: clientId, callback: (r) => cb.current(r.credential) })
      window.google.accounts.id.renderButton(box.current, { theme: 'filled_black', size: 'large', shape: 'pill', text: 'continue_with', width: 320 })
    }).catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [clientId])
  if (clientId && !failed) return <div className={`lg-google-box${disabled ? ' off' : ''}`} ref={box} />
  return (
    <button type="button" className="lg-google" disabled title={failed ? 'Google could not be reached' : 'Google sign-in is not set up on this server yet'}>
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
        <path fill="#EA4335" d="M12 10.2v3.9h5.4c-.2 1.3-1.6 3.8-5.4 3.8-3.3 0-5.9-2.7-5.9-6s2.6-6 5.9-6c1.9 0 3.1.8 3.8 1.5l2.6-2.5C16.8 3.4 14.6 2.4 12 2.4 6.7 2.4 2.4 6.7 2.4 12s4.3 9.6 9.6 9.6c5.5 0 9.2-3.9 9.2-9.4 0-.6-.1-1.1-.2-1.6H12z" />
      </svg>
      Continue with Google
      <small>{failed ? 'unavailable' : 'not set up yet'}</small>
    </button>
  )
}
