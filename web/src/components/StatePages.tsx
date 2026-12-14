// Whole-page states in the same calm card: an address that leads nowhere, a page the person may not open, and the
// API not answering. Each sets the tab title and offers a way forward; none of them is a red error.
import { useState, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import { accessOf, type Access } from '../auth/access'
import { loginPath } from '../auth/next'
import { useTitle } from '../hooks/useTitle'
import { Art, type ArtName } from './Art'
import { Brand } from './Brand'
import { Button } from './Button'
import { cx } from './cx'

/** The shared card. `full` fills the screen and shows the brand (no top bar is on screen); otherwise it sits inside
 *  a layout that already has one. */
export function StateCard({ title, children, actions, full, brand, art }: { title: string; children?: ReactNode; actions?: ReactNode; full?: boolean; brand?: boolean; art?: ArtName }) {
  return (
    <div className={cx('state-page', full && 'state-page--full')}>
      <section className="state-card">
        {(brand ?? full) && <Brand className="state-card__brand" />}
        {art && <Art name={art} className="state-card__art" />}
        <h1 className="state-card__title" tabIndex={-1}>{title}</h1>
        {children}
        {actions && <div className="state-card__actions">{actions}</div>}
      </section>
    </div>
  )
}

/** An address that leads nowhere. Inside an area, pass its own way back: `<NotFound backTo="/db" backLabel="Database home" />`. */
export function NotFound({ title = 'That page could not be found', text = 'The address may be mistyped, or the page may have moved.', backTo, backLabel, actions, full }: {
  title?: string; text?: ReactNode; backTo?: string; backLabel?: string; actions?: ReactNode; full?: boolean
}) {
  useTitle('Page not found')
  return (
    <StateCard title={title} full={full} art="note-lost" actions={actions ?? (
      <>
        <Button variant="primary" to={backTo ?? '/'}>{backLabel ?? 'Go to the home page'}</Button>
        {!backTo && <Button to="/db">Open the database</Button>}
        {!backTo && <Button to="/docs">Read the docs</Button>}
      </>
    )}>
      <p>{text}</p>
    </StateCard>
  )
}

const NEED: Record<'editor' | 'admin', { title: string; why: string }> = {
  editor: { title: 'Read & write access needed', why: 'This page adds data, so it needs an account with read & write access.' },
  admin: { title: 'Admins only', why: 'This page makes changes for everyone, so it needs an admin account.' },
}

/** The way back from a closed page: the start of the area the person is in. */
function backFrom(pathname: string): { to: string; label: string } {
  if (pathname.startsWith('/tools')) return { to: '/tools', label: 'Back to the calculator' }
  if (pathname.startsWith('/settings')) return { to: '/settings', label: 'Back to settings' }
  if (pathname.startsWith('/docs')) return { to: '/docs', label: 'Back to the docs' }
  if (pathname.startsWith('/db')) return { to: '/db', label: 'Back to the database' }
  return { to: '/', label: 'Go to the home page' }
}

/** A page the signed-in person may not open. The words fit who they are: a guest is offered a sign-in with an
 *  account; an account is told who can give the access. The way back leads to the start of the area they are in. */
export function NotAllowed({ needs, role }: { needs: 'editor' | 'admin'; role?: string | null }) {
  const { pathname, search } = useLocation()
  const level: Access = accessOf(role)
  const n = NEED[needs]
  const back = backFrom(pathname)
  useTitle(n.title)
  const who = level === 'guest' ? 'You are looking around as a guest.'
    : level === 'editor' ? 'Your account can read everything and add data.'
      : 'Your account can read everything.'
  return (
    <StateCard title={n.title} actions={
      <>
        {level === 'guest'
          ? <Button variant="primary" to={loginPath(pathname + search, 'denied')}>Sign in with an account</Button>
          : null}
        <Button variant={level === 'guest' ? 'secondary' : 'primary'} to={back.to}>{back.label}</Button>
      </>
    }>
      <p>{who} {n.why}</p>
      {level !== 'guest' && <p>{needs === 'editor' ? 'An admin can give your account read & write access.' : 'Ask an admin if you need something changed here.'}</p>}
    </StateCard>
  )
}

/** The API gave no answer (down or restarting). Not a sign-out: the page tries again by itself (AuthContext) and
 *  the person can ask at once. */
export function Unreachable({ onRetry, full }: { onRetry: () => void | Promise<void>; full?: boolean }) {
  const [busy, setBusy] = useState(false)
  useTitle('Cannot reach the server')
  const again = async () => {
    setBusy(true)
    try { await onRetry() } finally { setBusy(false) }
  }
  return (
    <StateCard title="We cannot reach the server right now" full={full} actions={
      <>
        <Button variant="primary" busy={busy} onClick={() => void again()}>{busy ? 'Trying…' : 'Try again'}</Button>
        <Button to="/docs">Read the docs meanwhile</Button>
      </>
    }>
      <p role="status">It may be restarting, or your connection may have dropped. You are still signed in: this page tries again by itself every few seconds.</p>
    </StateCard>
  )
}
