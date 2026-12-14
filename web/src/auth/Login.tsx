// Sign-in page (/login): email and password, Google, or continue as a guest. Afterwards the visitor goes back to
// where they were heading (?next=), or to their own start page (Settings > Appearance; the database unless set).
// The page carries only the name and logo (which lead home), no site menu: one thing to do here. Beside the form a
// line of text types itself out one letter at a time; people who ask for less motion get the sentence as it is.
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { Brand, Button, Disclosure, Field, Msg, RoleBadge, SkipLink, TextInput } from '../components'
import { problem } from '../lib/errors'
import { MAIN_ID, useTitle } from '../hooks'
import { displayName, ROLE_ORDER, ROLES, type Access } from './access'
import { localPrefs, NAME_MAX, normalize } from '../settings/prefs'
import { useAuth, type AuthUser } from './useAuth'
import { safeNext, signInReason, type SignInReason } from './next'
import './login.css'
import artOrbits from '../assets/art/orbits.webp'

type Mode = 'in' | 'up'

/** Why the person was sent here (auth/RequireAuth.tsx adds ?reason=), said calmly above the form. */
const REASON: Record<SignInReason, string> = {
  ended: 'Your session has ended. Sign in again to carry on where you were.',
  denied: 'That page needs an account with more access. Sign in with one to open it.',
}

/** One short line per level for the panel beside the form (the full sentences are in auth/access.ts). */
const ROLE_SAYS: Record<Access, string> = {
  guest: 'Look around without an account. Nothing can be changed.',
  user: 'Keeps your place. Nothing can be changed.',
  editor: 'Adds data. An admin reviews it before it is published.',
  admin: 'Reviews and publishes the data, and runs the site.',
}

/** What to tell the person when sign-in or sign-up fails. The server's sentence is already plain ("Wrong email or
 *  password."), and a 401 here means a wrong password, not an ended session, so it is shown as it is. */
function whyNot(e: unknown): string {
  if (e instanceof ApiError && /^[A-Z][^{}<>\n]{2,200}[.!?]$/.test(e.message.trim())) return e.message.trim()
  return problem(e)
}

/** Where to go after signing in when no page asked for it: the account's start page, or this browser's for a guest. */
function startPage(u: AuthUser | null): string {
  const p = u && u.role !== 'guest' ? u.prefs : localPrefs()
  return normalize(p).start_page
}

export default function Login() {
  const { user, loading, status, retry, config, signIn, signUp, guest, google, signOut } = useAuth()
  const [params] = useSearchParams()
  const asked = params.get('next')
  const next = safeNext(asked)
  const reason = signInReason(params.get('reason'))
  const go = useNavigate()
  // a site that has switched new accounts off never offers the form, whatever the address says
  const signUpOn = config?.sign_up !== false
  const [wantUp, setWantUp] = useState(params.get('mode') === 'up')
  const mode: Mode = wantUp && signUpOn ? 'up' : 'in'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState<'' | 'form' | 'guest' | 'google'>('')
  const [error, setError] = useState('')
  const [taken, setTaken] = useState(false)
  // A guest sent here to create an account (?mode=up) or because a page needs more access (?reason=denied) wants the
  // form, not the "already signed in" card: its Continue would only lead back. Signing in replaces the guest session.
  const isGuest = user?.role === 'guest'
  const guestWantsForm = isGuest && (params.get('mode') === 'up' || reason === 'denied')

  useTitle('Sign in')

  const run = async (kind: 'form' | 'guest' | 'google', fn: () => Promise<unknown>) => {
    setBusy(kind)
    setError('')
    setTaken(false)
    try {
      const u = await fn()
      go(asked ? next : startPage(u as AuthUser | null), { replace: true })
    } catch (e) {
      setError(whyNot(e))
      setTaken(e instanceof ApiError && e.code === 'duplicate')
    } finally {
      setBusy('')
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    void run('form', () => (mode === 'in' ? signIn(email.trim(), password) : signUp(email.trim(), password, name.trim())))
  }
  const switchTo = (up: boolean) => { setWantUp(up); setError(''); setTaken(false) }
  const min = config?.password_min ?? 8
  const googleOn = !!config?.google_client_id

  return (
    <div className="lg skin-night">
      <SkipLink />
      <div className="lg-bg" aria-hidden="true"><span /><span /><span /></div>
      <header className="lg-top"><Brand /></header>

      <main className="lg-main" id={MAIN_ID} tabIndex={-1}>
        <section className="lg-pitch" aria-labelledby="lg-pitch-title">
          <img className="lg-orbit" src={artOrbits} alt="" decoding="async" />
          <Typed id="lg-pitch-title" lines={PITCH} />
          <ul className="lg-has" aria-label="What is inside">
            <li>Open database</li>
            <li>SQL console</li>
            <li>Vehicle calculator</li>
          </ul>
        </section>

        <div className="lg-side">
          <section className="lg-card" aria-labelledby="lg-title">
            {/* already signed in (a guest too): say who, and what they may do, before going on. Not while a
                sign-in from this form is finishing: that one moves on by itself. */}
            {user && !loading && !busy && !guestWantsForm ? (
              <div className="lg-already">
                <h1 id="lg-title">You are signed in as {displayName(user)}</h1>
                {user.email && <p className="lg-mail">{user.email}</p>}
                <RoleBadge role={user.role} className="lg-badge" />
                <Button variant="primary" size="lg" block onClick={() => go(asked ? next : startPage(user), { replace: true })}>Continue</Button>
                <Button size="lg" block className="lg-other" onClick={() => { void signOut(); setError(''); setPassword('') }}>Use a different account</Button>
              </div>
            ) : (
              <>
                <h1 id="lg-title">{mode === 'in' ? 'Welcome' : 'Create your account'}</h1>
                <p className="lg-sub">{mode === 'in' ? 'Sign in to open the database and the calculator.' : 'Free. You can browse the database and use the calculator. An admin can give you write access.'}</p>
                {reason && <Msg tone="info">{REASON[reason]}</Msg>}
                {status === 'unreachable' && (
                  <Msg tone="warning" title="We cannot reach the server right now.">
                    It may be restarting. We will keep trying, or you can <button type="button" className="link" onClick={() => void retry()}>try again now</button>.
                  </Msg>
                )}

                {googleOn && (
                  <>
                    <GoogleButton clientId={config?.google_client_id ?? null} disabled={!!busy}
                      onCredential={(c) => void run('google', () => google(c))} />
                    <div className="lg-or"><span>or with email</span></div>
                  </>
                )}

                <form onSubmit={submit} noValidate>
                  {mode === 'up' && (
                    <Field label="Name">
                      <TextInput value={name} onChange={setName} autoComplete="name" placeholder="How we should call you" maxLength={NAME_MAX} />
                    </Field>
                  )}
                  <Field label="Email">
                    <TextInput type="email" value={email} onChange={setEmail} autoComplete="email" required placeholder="you@example.org" autoFocus />
                  </Field>
                  <Field label="Password">
                    <span className="lg-pass">
                      <TextInput type={show ? 'text' : 'password'} value={password} onChange={setPassword} required minLength={min}
                        autoComplete={mode === 'in' ? 'current-password' : 'new-password'} placeholder={mode === 'up' ? `At least ${min} characters` : ''} />
                      <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? 'Hide password' : 'Show password'}>{show ? 'Hide' : 'Show'}</button>
                    </span>
                  </Field>
                  {error && <Msg bad={error} />}
                  {taken && <Button size="sm" className="lg-instead" onClick={() => switchTo(false)}>Sign in instead</Button>}
                  <Button type="submit" variant="primary" size="lg" block busy={busy === 'form'} className="lg-primary"
                    disabled={!!busy || !email || password.length < (mode === 'up' ? min : 1)}>
                    {busy === 'form' ? (mode === 'in' ? 'Signing in…' : 'Creating account…') : mode === 'in' ? 'Sign in' : 'Create account'}
                  </Button>
                </form>

                {mode === 'in' && (
                  <Disclosure summary="Forgot your password?" className="lg-forgot">
                    <p>An admin can set a new one for you. Ask them to open Settings, then Users &amp; roles.</p>
                  </Disclosure>
                )}

                <p className="lg-switch">
                  {mode === 'in'
                    ? signUpOn
                      ? <>New here? <button type="button" onClick={() => switchTo(true)}>Create an account</button></>
                      : <>New accounts are by invitation. Ask an admin for one.</>
                    : <>Have an account? <button type="button" onClick={() => switchTo(false)}>Sign in</button></>}
                </p>

                {config?.guest !== false && !isGuest && (
                  <Button size="lg" block className="lg-guest" disabled={!!busy} busy={busy === 'guest'} onClick={() => void run('guest', guest)}>
                    {busy === 'guest' ? 'Signing in…' : 'Continue as a guest'}
                    <small>Look around without an account</small>
                  </Button>
                )}
              </>
            )}
          </section>

          {/* the four levels of access, behind a click so the page stays quiet */}
          <Disclosure summary="What can I do with each kind of access?" className="lg-roles-fold">
            <RoleList />
          </Disclosure>
        </div>
      </main>
    </div>
  )
}

const PITCH = ['Every number, traced to its source.', 'Carbon numbers for India’s vehicles.', 'Open data, checked by people.']

/** A heading that types its lines out one letter at a time, holds, takes the line back and types the next. Screen
 *  readers get the first line as the heading's name and none of the motion; so does anyone who asked for less motion
 *  (and a browser without matchMedia), who sees that line whole. */
function Typed({ id, lines }: { id: string; lines: string[] }) {
  const [still] = useState(() => typeof window.matchMedia !== 'function' || window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [at, setAt] = useState({ line: 0, n: still ? lines[0].length : 0, back: false })
  useEffect(() => {
    if (still) return
    const full = lines[at.line].length
    const [ms, next] = !at.back && at.n < full ? [55, { ...at, n: at.n + 1 }]
      : !at.back ? [2800, { ...at, back: true }]
      : at.n > 0 ? [24, { ...at, n: at.n - 1 }]
      : [400, { line: (at.line + 1) % lines.length, n: 0, back: false }]
    const t = setTimeout(() => setAt(next), ms)
    return () => clearTimeout(t)
  }, [at, still, lines])
  return (
    <h2 id={id} aria-label={lines[0]}>
      <span aria-hidden="true" className="lg-typed">
        {[...lines[at.line].slice(0, at.n)].map((ch, i) => <span key={`${at.line}-${i}`} className="lg-ch">{ch}</span>)}
        <span className={still ? 'lg-caret lg-caret--still' : 'lg-caret'} />
      </span>
    </h2>
  )
}

/** The four levels of access, in the words of auth/access.ts, folded under the form. */
function RoleList() {
  return (
    <ul className="lg-roles">
      {ROLE_ORDER.map((r) => (
        <li key={r}><b>{ROLES[r].short}</b><span>{ROLE_SAYS[r]}</span></li>
      ))}
    </ul>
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

/** Google's own button. Only shown when the server has a client id; if Google's script cannot load, the form below
 *  is still there, so a small note says so instead of a dead button. */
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
  if (failed) return <p className="lg-google-note">Google sign-in could not load. Use your email below.</p>
  return <div className={`lg-google-box${disabled ? ' off' : ''}`} ref={box} />
}
