// The one top bar of the whole product: landing, sign-in, database, calculator, docs and settings all render this
// component. 56px, sticky.
//   left    brand mark + "BharatLCA" + the area (Database, Calculator, Docs, Settings)
//   middle  an optional slot for the area's own control (the database's search box)
//   nav     Home, Database, Calculator, Docs: always these four, in this order, the current one marked
//   right   theme switch (app skin only), the settings gear and the account menu when signed in, or "Sign in"
// At 860px and under the links fold into a menu button that opens a sheet (links, Settings, Sign out, each at
// least 44px high). An area's own pages (calculator pages, database sections) are never in this bar: they live in
// the side list (components/AppSide.tsx). The site banner an admin set renders under the bar on every surface.
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { loginPath } from '../auth/next'
import UserMenu from '../auth/UserMenu'
import { useDismiss } from '../hooks/useDismiss'
import { useFocusBack } from '../hooks/useFocusBack'
import SiteBanner from '../settings/SiteBanner'
import { Brand } from './Brand'
import { Button, IconButton } from './Button'
import { cx } from './cx'
import { Icon } from './Icon'
import { CALCULATOR_PATH, CLOSE_PATH, DATABASE_PATH, DOCS_PATH, GEAR_PATH, HOME_PATH, MENU_PATH, SIGN_IN_PATH, SIGN_OUT_PATH } from './icons'
import { ThemeSwitch } from './ThemeSwitch'

export type Area = 'Database' | 'Calculator' | 'Docs' | 'Settings'

/** The site's four places, in the one order and wording used everywhere. */
const NAV: { to: string; label: string; end?: boolean; icon: string }[] = [
  { to: '/', label: 'Home', end: true, icon: HOME_PATH },
  { to: '/db', label: 'Database', icon: DATABASE_PATH },
  { to: '/tools', label: 'Calculator', icon: CALCULATOR_PATH },
  { to: '/docs', label: 'Docs', icon: DOCS_PATH },
]

const isPublic = (path: string) => path === '/' || path === '/docs' || path.startsWith('/docs/')

export function AppTopBar({ area, skin = 'app', overlay, children }: {
  /** the area this page belongs to, shown after the brand; none on the landing and sign-in pages */
  area?: Area | null
  /** app: light or dark with the theme switch. night: the landing and sign-in look, always dark, no switch */
  skin?: 'app' | 'night'
  /** lie over the top of the page, clear until the page scrolls (the landing page's hero) */
  overlay?: boolean
  /** the middle slot: the area's own control (hidden at 860px and under) */
  children?: ReactNode
}) {
  const { user, loading, signOut } = useAuth()
  const { pathname, search } = useLocation()
  const go = useNavigate()
  const here = pathname + search
  const onLogin = pathname === '/login'
  const night = skin === 'night'

  // the sheet is open for one address only: moving to another page closes it
  const [openAt, setOpenAt] = useState<string | null>(null)
  const open = openAt === here
  const close = useCallback(() => setOpenAt(null), [])
  const wrap = useRef<HTMLDivElement>(null)
  const menuBtn = useRef<HTMLButtonElement>(null)
  const sheetId = useId()
  useDismiss(open, wrap, close)
  useFocusBack(open, menuBtn)

  // over a hero the bar is clear until the page has scrolled a little
  const [solid, setSolid] = useState(false)
  useEffect(() => {
    if (!overlay) return
    const on = () => setSolid(window.scrollY > 24)
    on()
    window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [overlay])

  // sticky side lists sit just under the bar, whose height grows with the site banner: publish the real height
  useEffect(() => {
    const el = wrap.current
    if (!el || overlay || typeof ResizeObserver === 'undefined') return
    const root = document.documentElement
    const put = () => root.style.setProperty('--top-offset', `${Math.ceil(el.getBoundingClientRect().height)}px`)
    put()
    const watch = new ResizeObserver(put)
    watch.observe(el)
    return () => { watch.disconnect(); root.style.removeProperty('--top-offset') }
  }, [overlay])

  const leave = async () => { close(); await signOut(); if (!isPublic(pathname)) go('/login') }
  const signIn = loginPath(here)

  return (
    <div ref={wrap} className={cx('app-top-wrap', overlay && 'app-top-wrap--overlay', night && 'skin-night')}>
      <header className={cx('app-top', (solid || open) && 'is-solid')}>
        <Brand area={area} />
        {children && <div className="app-top__slot">{children}</div>}
        <nav className="app-top__nav" aria-label="Site">
          {NAV.map((n) => <NavLink key={n.to} to={n.to} end={n.end} className="app-top__link">{n.label}</NavLink>)}
        </nav>
        <div className="app-top__actions">
          {!night && <ThemeSwitch className="app-top__tablet-up" />}
          {user && <IconButton to="/settings" label="Settings" icon={GEAR_PATH} className="app-top__desktop-only"
            aria-current={pathname.startsWith('/settings') ? 'page' : undefined} />}
          {user ? <UserMenu /> : !loading && !onLogin && <Button to={signIn} size="sm" className="app-top__signin">Sign in</Button>}
          <IconButton ref={menuBtn} label={open ? 'Close the menu' : 'Menu'} icon={open ? CLOSE_PATH : MENU_PATH} className="app-top__menu-btn"
            aria-expanded={open} aria-controls={open ? sheetId : undefined} onClick={() => setOpenAt(open ? null : here)} />
        </div>
      </header>
      {open && (
        <>
          <nav id={sheetId} className="app-sheet" aria-label="Menu">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end} className="app-sheet__item" onClick={close}><Icon d={n.icon} />{n.label}</NavLink>
            ))}
            <hr className="app-sheet__rule" />
            {user && <NavLink to="/settings" className="app-sheet__item" onClick={close}><Icon d={GEAR_PATH} />Settings</NavLink>}
            {!night && <div className="app-sheet__row app-top__phone-only"><span>Colour theme</span><ThemeSwitch /></div>}
            {user
              ? <button type="button" className="app-sheet__item" onClick={() => void leave()}><Icon d={SIGN_OUT_PATH} />Sign out</button>
              : !onLogin && <NavLink to={signIn} className="app-sheet__item" onClick={close}><Icon d={SIGN_IN_PATH} />Sign in</NavLink>}
          </nav>
          <button type="button" className="app-scrim" aria-label="Close the menu" tabIndex={-1} onClick={close} />
        </>
      )}
      <SiteBanner />
    </div>
  )
}
