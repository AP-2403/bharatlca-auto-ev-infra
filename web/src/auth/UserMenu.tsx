// The signed-in person, top right of every page: who they are, what they may do, and a way out. The button shows
// their initial and name (the initial alone on narrow screens); the menu holds the access level in words,
// Settings, and Sign out. A second, visible "Sign out" sits next to the button on wide screens.
import { useCallback, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { RoleBadge } from '../components/Badge'
import { Button } from '../components/Button'
import { Icon } from '../components/Icon'
import { GEAR_PATH, SHIELD_PATH } from '../components/icons'
import { useDismiss } from '../hooks/useDismiss'
import { useFocusBack } from '../hooks/useFocusBack'
import { accessOf, displayName, roleCan } from './access'
import { useAuth } from './useAuth'
import './usermenu.css'

/** Pages anyone may read: signing out there keeps the person where they are. */
const isPublic = (path: string) => path === '/' || path === '/docs' || path.startsWith('/docs/')

export default function UserMenu() {
  const { user, signOut } = useAuth()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const btn = useRef<HTMLButtonElement>(null)
  const go = useNavigate()
  const { pathname } = useLocation()
  const close = useCallback(() => setOpen(false), [])
  useDismiss(open, box, close)
  useFocusBack(open, btn)
  if (!user) return null
  const level = accessOf(user.role)
  const name = displayName(user)
  const leave = async () => { setOpen(false); await signOut(); if (!isPublic(pathname)) go('/login') }
  const to = (path: string) => { setOpen(false); go(path) }
  return (
    <div className="um" ref={box}>
      <button type="button" ref={btn} className="um-btn" aria-expanded={open} aria-haspopup="true" aria-label={`Account menu: ${name}`}
        onClick={() => setOpen((o) => !o)}>
        <span className="avatar" data-role={level} aria-hidden="true">{name.slice(0, 1).toUpperCase()}</span>
        <span className="um-name">{name}</span>
      </button>
      {open && (
        <div className="um-pop popover__panel popover__panel--right" role="dialog" aria-label="Your account">
          <strong>{name}</strong>
          {user.email && <span className="um-mail">{user.email}</span>}
          <RoleBadge role={level} />
          <p>{roleCan(level)}</p>
          {user.role === 'guest' && <Button variant="primary" size="sm" onClick={() => to('/login?mode=up')}>Create account</Button>}
          <nav className="menu" aria-label="Settings">
            <button type="button" className="menu__item" onClick={() => to('/settings')}><Icon d={GEAR_PATH} size={16} />Settings</button>
            {level === 'admin' && <button type="button" className="menu__item" onClick={() => to('/settings/users')}><Icon d={SHIELD_PATH} size={16} />Administration</button>}
          </nav>
          <Button block onClick={() => void leave()}>Sign out</Button>
        </div>
      )}
      <Button variant="ghost" size="sm" className="um-signout" onClick={() => void leave()}>Sign out</Button>
    </div>
  )
}
