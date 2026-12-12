// Addresses around signing in: where to go afterwards, and the sign-in address that remembers where a person was.

/** Where to go after signing in: only addresses inside this app, never another site. */
export function safeNext(next: string | null): string {
  // browsers drop tabs and newlines in an address and read "/\" like "//", so either would lead to another site
  const n = next?.replace(/[\t\n\r]/g, '') ?? ''
  return n.startsWith('/') && !/^\/[/\\]/.test(n) && !n.startsWith('/login') ? n : '/db'
}

/** Why a person is being sent to sign in. ended: their session stopped while a page was open. denied: the page
 *  needs an account with more access than the one they have. The sign-in page shows a calm note for each. */
export type SignInReason = 'ended' | 'denied'

export function signInReason(v: string | null): SignInReason | null {
  return v === 'ended' || v === 'denied' ? v : null
}

/** The sign-in address that comes back to `next` afterwards. */
export function loginPath(next: string, reason?: SignInReason | null): string {
  const p = new URLSearchParams({ next })
  if (reason) p.set('reason', reason)
  return `/login?${p}`
}
