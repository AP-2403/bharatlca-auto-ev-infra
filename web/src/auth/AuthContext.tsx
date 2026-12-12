// Who is signed in, for the whole app. The session itself is an HttpOnly cookie the API sets (api/auth.py): the
// browser keeps it, this file never sees it. Roles (auth/access.ts): guest and user read; editor also adds data;
// admin also approves, publishes and administers. The API decides; these checks only choose what to show.
// Personal settings (settings/prefs.ts) ride along: an account's come from the server (/auth/me user.prefs) and are
// saved there (PUT /me/prefs); a guest's or visitor's stay in this browser.
// Three things can be true after the first check: someone is signed in, nobody is, or the API could not be
// reached at all (status 'unreachable': it is down or restarting). The last is NOT "signed out": guarded pages
// then show a calm "cannot reach the server" screen with a retry (auth/RequireAuth.tsx) instead of the sign-in
// form, and the check repeats by itself every few seconds until the API answers.
// The guard (RequireAuth) and safeNext live in auth/RequireAuth.tsx and auth/next.ts; useAuth and the shared types
// in auth/useAuth.ts (a file of components only keeps fast refresh working).
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { me as meApi } from '../api/account'
import { ApiError, onSessionEnded, request, send } from '../api/client'
import { applyPrefs, localPrefs, normalize, saveLocalPrefs, type Prefs } from '../settings/prefs'
import { setTheme, setThemeSaver } from '../theme'
import { Ctx, RETRY_MS, type Auth, type AuthStatus, type AuthUser, type Config, type Session } from './useAuth'

const NO_PREFS: Prefs = {}
const post = (path: string, body?: unknown) =>
  request<Session>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

/** No answer at all (network down) or a server-side failure: the API cannot say who is signed in. */
const cannotSay = (e: unknown) => !(e instanceof ApiError) || e.status >= 500

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [status, setStatus] = useState<AuthStatus>('checking')
  const [ended, setEnded] = useState(false)
  const [config, setConfig] = useState<Config | null>(null)
  const [local, setLocal] = useState<Prefs>(localPrefs)
  // who is signed in, readable at once by callbacks: `put` sets it together with the state, so a 401 that arrives
  // right after sign-in already knows there was a session to end (the effect keeps it in step with prefs changes)
  const userRef = useRef(user)
  useEffect(() => { userRef.current = user }, [user])
  const put = useCallback((u: AuthUser | null) => { userRef.current = u; setUser(u) }, [])
  const live = useRef(true)
  useEffect(() => { live.current = true; return () => { live.current = false } }, [])

  /** Ask who is signed in. A network failure or a 5xx leaves the person as they were and marks the API unreachable. */
  const check = useCallback(() => request<Session>('/auth/me').then(
    (s) => { if (live.current) { put(s.user); setStatus('ok') } },
    (e: unknown) => {
      if (!live.current) return
      if (cannotSay(e)) setStatus('unreachable')
      else { put(null); setStatus('ok') }
    },
  ), [put])
  const loadConfig = useCallback(() => request<Config>('/auth/config').then(
    (c) => { if (live.current) setConfig(c) },
    () => { /* the defaults stand */ },
  ), [])
  useEffect(() => { void check(); void loadConfig() }, [check, loadConfig])
  // while the API is unreachable, keep asking quietly; the screens change by themselves when it answers
  useEffect(() => {
    if (status !== 'unreachable') return
    const t = setInterval(() => { void check(); if (!config) void loadConfig() }, RETRY_MS)
    return () => clearInterval(t)
  }, [status, check, loadConfig, config])
  // a data call answered 401: the session has ended, so forget the user; RequireAuth sends them to /login with the reason
  useEffect(() => onSessionEnded(() => { if (userRef.current) setEnded(true); put(null) }), [put])
  const take = useCallback((s: Session) => { put(s.user); setStatus('ok'); setEnded(false); return s.user! }, [put])
  const loading = status === 'checking'

  const isAccount = !!user && user.role !== 'guest' && user.id != null
  const serverPrefs = isAccount ? (user!.prefs as Prefs | undefined) ?? NO_PREFS : null
  // put in force at once (before the screens render) for the formatters; an account's saved theme replaces this browser's
  const prefs = useMemo(() => applyPrefs(serverPrefs ?? local), [serverPrefs, local])
  const savedTheme = isAccount ? (serverPrefs as Prefs).theme : undefined
  useEffect(() => { if (savedTheme) setTheme(savedTheme, { save: false }) }, [savedTheme, user?.id])

  const savePrefs = useCallback(async (patch: Prefs) => {
    const u = userRef.current
    if (!u || u.role === 'guest' || u.id == null) {
      if (patch.theme) setTheme(patch.theme, { save: false })
      setLocal((p) => { const next = { ...p, ...patch }; saveLocalPrefs(next); return next })
      return
    }
    const before = (u.prefs ?? {}) as Prefs
    const merged = { ...before, ...patch }
    setUser((x) => (x && x.id === u.id ? { ...x, prefs: merged } : x))
    if (patch.theme) setTheme(patch.theme, { save: false })
    try {
      const saved = await meApi.savePrefs(merged)
      setUser((x) => (x && x.id === u.id ? { ...x, prefs: (saved ?? merged) as AuthUser['prefs'] } : x))
    } catch (e) {
      setUser((x) => (x && x.id === u.id ? { ...x, prefs: before } : x))
      if (patch.theme) setTheme(normalize(before).theme, { save: false })
      throw e
    }
  }, [])
  // the theme switch in the top bar saves to the account too
  useEffect(() => (isAccount ? setThemeSaver((theme) => { savePrefs({ theme }).catch(() => { /* the switch still works for this visit */ }) }) : undefined),
    [isAccount, savePrefs])

  const refresh = useCallback(async () => {
    const s = await request<Session>('/auth/me')
    put(s.user)
    setStatus('ok')
  }, [put])
  const refreshConfig = useCallback(async () => {
    const c = await request<Config>('/auth/config')
    setConfig(c)
  }, [])

  const value = useMemo<Auth>(() => ({
    user, loading, status, ended, retry: check, config, prefs, isAccount,
    signIn: (email, password) => post('/auth/login', { email, password }).then(take),
    signUp: (email, password, name) => post('/auth/register', { email, password, name }).then(take),
    google: (credential) => post('/auth/google', { credential }).then(take),
    guest: () => post('/auth/guest').then(take),
    signOut: async () => {
      await send('/auth/logout', { method: 'POST' }).catch(() => {})
      setEnded(false)
      put(null)
    },
    savePrefs, refresh, refreshConfig,
  }), [user, loading, status, ended, check, config, prefs, isAccount, take, savePrefs, refresh, refreshConfig, put])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
