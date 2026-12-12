// What the rest of the app reads about who is signed in (auth/AuthContext.tsx provides it): the hook, the shared
// types and the two constants. Kept apart from the provider so that file exports components only.
import { createContext, useContext } from 'react'
import type { Schemas } from '../api/client'
import type { FullPrefs, Prefs } from '../settings/prefs'

export type AuthUser = Schemas['AuthUser']
export type Config = { google_client_id: string | null; guest: boolean; sign_up: boolean; password_min: number; read_only?: boolean }
export type Session = { user: AuthUser | null }

/** The words the API answers with while read-only maintenance is on (api/settings.py READ_ONLY_TEXT). */
export const READ_ONLY_TEXT = 'The database is in read-only maintenance. Try again later.'

/** checking: the first check is running; ok: it answered (signed in or not); unreachable: the API gave no answer */
export type AuthStatus = 'checking' | 'ok' | 'unreachable'
/** How often the sign-in check repeats while the API cannot be reached. */
export const RETRY_MS = 10_000

export type Auth = {
  user: AuthUser | null
  /** the first check is still running */
  loading: boolean
  status: AuthStatus
  /** why nobody is signed in any more: the session ended while a page was open (expired, signed out elsewhere) */
  ended: boolean
  /** ask the API again who is signed in (the "Try again" of the unreachable screen) */
  retry: () => Promise<void>
  config: Config | null
  /** personal settings in force: the account's, or this browser's for a guest or visitor */
  prefs: FullPrefs
  /** an account (user, editor or admin) rather than a guest: may save settings on the server */
  isAccount: boolean
  signIn: (email: string, password: string) => Promise<AuthUser>
  signUp: (email: string, password: string, name: string) => Promise<AuthUser>
  google: (credential: string) => Promise<AuthUser>
  guest: () => Promise<AuthUser>
  signOut: () => Promise<void>
  /** change some personal settings; an account's are saved on the server (and put back if that fails) */
  savePrefs: (patch: Prefs) => Promise<void>
  /** read /auth/me again (after a name change, say) */
  refresh: () => Promise<void>
  /** read /auth/config again (after an admin changed the site settings) */
  refreshConfig: () => Promise<void>
}

export const Ctx = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const a = useContext(Ctx)
  if (!a) throw new Error('useAuth outside AuthProvider')
  return a
}

/** Why the signed-in person cannot add or change data right now (read-only maintenance), or null when they can.
 *  Admins are never held back: they keep working during maintenance (A-AUTH-13). */
export function useWriteBlock(): string | null {
  const { user, config } = useAuth()
  return config?.read_only && user?.role !== 'admin' ? READ_ONLY_TEXT : null
}
