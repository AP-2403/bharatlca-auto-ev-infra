// The guard around every screen that needs a sign-in (a guest is enough to read). What it shows:
//   - the first check is running: a calm loading page;
//   - the API cannot be reached: "cannot reach the server" with Try again (never the sign-in form: the person may
//     well still be signed in);
//   - nobody is signed in: on to /login, which comes back here afterwards (with reason=ended when the session
//     stopped while this page was open);
//   - signed in, but the page needs more access (role="editor" adds data, role="admin" runs the site): a plain
//     explanation in place of the page, with a way forward.
import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Loading } from '../components/Feedback'
import { NotAllowed, Unreachable } from '../components/StatePages'
import { atLeast } from './access'
import { useAuth } from './useAuth'
import { loginPath } from './next'

export function RequireAuth({ children, role }: { children: ReactNode; role?: 'editor' | 'admin' }) {
  const { user, status, ended, retry } = useAuth()
  const where = useLocation()
  if (status === 'checking') return <div className="state-page state-page--full"><Loading label="Checking your sign-in" /></div>
  if (!user && status === 'unreachable') return <Unreachable onRetry={retry} full />
  if (!user) return <Navigate to={loginPath(where.pathname + where.search, ended ? 'ended' : null)} replace />
  if (role && !atLeast(user.role, role)) return <NotAllowed needs={role} role={user.role} />
  return <>{children}</>
}
