// Settings (/settings, /settings/:section): personal settings for everyone signed in, and an Administration group
// for admins. A list of sections on the left (one menu on phones), the open section on the right as cards.
// A guest sees Appearance (kept in this browser) and an invitation to create an account. Admin sections are not
// shown to anyone else, and the API refuses their calls anyway (/admin/* requires an admin, api/auth.py).
// Built from the shared kit: the top bar, AppSide for the list of sections (one menu on phones), PageShell for the page.
import type { ReactNode } from 'react'
import { Navigate, useParams } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { AppSide, AppTopBar, ErrorBoundary, NotAllowed, PageShell, SkipLink, type SideGroup } from '../components'
import { MAIN_ID } from '../hooks'
import { ActivitySection, DatabaseSection, SessionsSection, SettingsGroup, SiteSection, UsersSection } from './admin'
import { AppearanceSection, ConsoleSection, DataSection, GuestCard, ProfileSection, SecuritySection, TokensSection } from './personal'
import './settings.css'

type Who = 'everyone' | 'account' | 'admin'
type Section = { id: string; label: string; who: Who; body: () => ReactNode }

const PERSONAL: Section[] = [
  { id: 'profile', label: 'Profile', who: 'account', body: () => <ProfileSection /> },
  { id: 'security', label: 'Password & security', who: 'account', body: () => <SecuritySection /> },
  { id: 'appearance', label: 'Appearance', who: 'everyone', body: () => <AppearanceSection /> },
  { id: 'console', label: 'Query', who: 'account', body: () => <ConsoleSection /> },
  { id: 'tokens', label: 'API tokens', who: 'account', body: () => <TokensSection /> },
  { id: 'data', label: 'Your data', who: 'account', body: () => <DataSection /> },
]

const ADMIN: Section[] = [
  { id: 'users', label: 'Users & roles', who: 'admin', body: () => <UsersSection /> },
  { id: 'sessions', label: 'Sessions', who: 'admin', body: () => <SessionsSection /> },
  {
    id: 'access', label: 'Sign-in & access', who: 'admin',
    body: () => <SettingsGroup group="access" title="Joining and signing in" intro="Who can join, how they sign in, and how long they stay signed in." />,
  },
  {
    id: 'limits', label: 'Limits', who: 'admin',
    body: () => <SettingsGroup group="limits" title="Query and request limits" intro="The Query page's row and time limits, and how many requests one address may make each minute. Lower them if the site is slow under load." />,
  },
  { id: 'site', label: 'Site', who: 'admin', body: () => <SiteSection /> },
  { id: 'activity', label: 'Account activity', who: 'admin', body: () => <ActivitySection /> },
  { id: 'database', label: 'Database', who: 'admin', body: () => <DatabaseSection /> },
]

const SECTIONS = [...PERSONAL, ...ADMIN]

export default function SettingsPage() {
  const { section } = useParams()
  const { user, isAccount } = useAuth()
  const isAdmin = user?.role === 'admin'
  const mayOpen = (s: Section) => s.who === 'everyone' || (s.who === 'account' && isAccount) || (s.who === 'admin' && isAdmin)
  const personal = PERSONAL.filter(mayOpen)
  const adminSections = isAdmin ? ADMIN : []
  const current = SECTIONS.find((s) => s.id === section)

  if (!user) return null
  if (!section) return <Navigate to={`/settings/${personal[0].id}`} replace />
  if (!current) return <Navigate to="/settings" replace />

  const item = (s: Section) => ({ to: `/settings/${s.id}`, label: s.label })
  const groups: SideGroup[] = [
    { title: isAccount ? 'Your account' : 'This browser', items: personal.map(item) },
    ...(adminSections.length ? [{ title: 'Administration', items: adminSections.map(item) }] : []),
  ]
  const allowed = mayOpen(current)
  return (
    <div className="app-frame set-app">
      <SkipLink />
      <AppTopBar area="Settings" />
      <div className="app-body">
        <AppSide label="Settings sections" groups={groups} menuLabel="Section" />
        <main className="app-main" id={MAIN_ID} tabIndex={-1}>
          <ErrorBoundary resetKey={current.id}>
            {allowed ? (
              <PageShell title={current.label} tabTitle={`${current.label} · Settings`} width="narrow" align="start">
                <div className="set-cards enter" key={current.id}>
                  {current.body()}
                  {!isAccount && current.id === 'appearance' && <GuestCard />}
                </div>
              </PageShell>
            ) : current.who === 'admin' ? <NotAllowed needs="admin" role={user.role} /> : (
              <PageShell title="Settings" width="narrow" align="start"><div className="set-cards"><GuestCard /></div></PageShell>
            )}
          </ErrorBoundary>
        </main>
      </div>
    </div>
  )
}
