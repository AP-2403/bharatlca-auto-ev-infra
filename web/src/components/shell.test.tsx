// @vitest-environment jsdom
// The app's frame: the one top bar every surface renders, the boundary that catches a screen that fails, and the
// whole-page states (not found, not allowed, server unreachable).
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { lazyPage } from '../lib/loadOnce'
import { callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import { AppTopBar, ErrorBoundary, NotAllowed, NotFound, Unreachable, type Area } from './index'

const BANNER_OFF = { on: false, text: '', tone: 'info' }

function Where() {
  const at = useLocation()
  return <p data-testid="where">{at.pathname + at.search}</p>
}

/** The bar as each surface renders it, at an address of that surface. */
const SURFACES: { name: string; at: string; area: Area | null; night?: boolean }[] = [
  { name: 'landing', at: '/', area: null, night: true },
  { name: 'sign-in', at: '/login', area: null, night: true },
  { name: 'database', at: '/db/t/process', area: 'Database' },
  { name: 'calculator', at: '/tools/compare', area: 'Calculator' },
  { name: 'docs', at: '/docs/methodology', area: 'Docs' },
  { name: 'settings', at: '/settings', area: 'Settings' },
]

function showBar(at: string, user: unknown, props: { area?: Area | null; skin?: 'app' | 'night'; overlay?: boolean; children?: React.ReactNode } = {}) {
  const f = mockApi({ 'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /site/banner': BANNER_OFF, 'POST /auth/logout': { user: null } })
  const view = render(
    <MemoryRouter initialEntries={[at]}>
      <AuthProvider>
        <AppTopBar {...props} />
        <Where />
      </AuthProvider>
    </MemoryRouter>,
  )
  return { f, view }
}
const siteNav = () => screen.getByRole('navigation', { name: 'Site' })
const settled = (f: ReturnType<typeof mockApi>) => waitFor(() => expect(callsTo(f, 'GET /auth/me')).toHaveLength(1))

describe('AppTopBar', () => {
  it.each(SURFACES)('on $name shows the same four places in the same order, with the same addresses', async ({ at, area, night }) => {
    const { f } = showBar(at, USERS.guest, { area, skin: night ? 'night' : 'app' })
    await settled(f)
    const links = within(siteNav()).getAllByRole('link')
    expect(links.map((l) => `${l.textContent} ${l.getAttribute('href')}`)).toEqual(['Home /', 'Database /db', 'Calculator /tools', 'Docs /docs'])
    expect(links.every((l) => l.className.split(' ')[0] === 'app-top__link')).toBe(true)
    // the brand, then the area in words
    const brand = screen.getByRole('link', { name: area ? `BharatLCA ${area}: home page` : 'BharatLCA: home page' })
    expect(brand.getAttribute('href')).toBe('/')
    expect(brand.querySelector('.brand__area')?.textContent ?? null).toBe(area)
  })

  it.each([
    ['/', 'Home'], ['/db', 'Database'], ['/db/t/process/steel', 'Database'], ['/tools', 'Calculator'], ['/tools/compare', 'Calculator'],
    ['/docs/methodology', 'Docs'], ['/settings', null], ['/login', null],
  ])('at %s marks %s as the current place', async (at, current) => {
    const { f } = showBar(at, USERS.guest)
    await settled(f)
    const marked = within(siteNav()).getAllByRole('link').filter((l) => l.getAttribute('aria-current') === 'page').map((l) => l.textContent)
    expect(marked).toEqual(current ? [current] : [])
  })

  it('signed out: offers Sign in, which comes back to this page; no account button and no settings gear', async () => {
    const { f } = showBar('/docs/methodology?x=1', null, { area: 'Docs' })
    await settled(f)
    const signIn = await screen.findByRole('link', { name: 'Sign in' })
    expect(signIn.getAttribute('href')).toBe('/login?next=%2Fdocs%2Fmethodology%3Fx%3D1')
    expect(screen.queryByRole('link', { name: 'Settings' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Account menu/ })).toBeNull()
  })

  it('on the sign-in page itself there is no Sign in button', async () => {
    const { f } = showBar('/login', null, { skin: 'night' })
    await settled(f)
    await act(async () => {})
    expect(screen.queryByRole('link', { name: 'Sign in' })).toBeNull()
  })

  it('signed in: the settings gear and the account button, on every surface', async () => {
    const { f } = showBar('/settings', USERS.editor, { area: 'Settings' })
    await settled(f)
    const gear = await screen.findByRole('link', { name: 'Settings' })
    expect(gear.getAttribute('href')).toBe('/settings')
    expect(gear.getAttribute('aria-current')).toBe('page')
    expect(screen.getByRole('button', { name: /Account menu/ })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Sign in' })).toBeNull()
  })

  it('the app skin has the theme switch; the night skin (landing, sign-in) never does', async () => {
    const app = showBar('/db', USERS.guest, { area: 'Database' })
    await settled(app.f)
    expect(screen.getByRole('radiogroup', { name: 'Colour theme' })).toBeTruthy()
    expect(app.view.container.querySelector('.app-top-wrap')?.className).toBe('app-top-wrap')
    app.view.unmount()
    const night = showBar('/', USERS.guest, { skin: 'night', overlay: true })
    await settled(night.f)
    expect(screen.queryByRole('radiogroup', { name: 'Colour theme' })).toBeNull()
    expect(night.view.container.querySelector('.app-top-wrap')?.className).toBe('app-top-wrap app-top-wrap--overlay skin-night')
  })

  it('puts an area control in the middle slot', async () => {
    const { f, view } = showBar('/db', USERS.guest, { area: 'Database', children: <input aria-label="Search all tables" /> })
    await settled(f)
    expect(view.container.querySelector('.app-top__slot input')).toBe(screen.getByLabelText('Search all tables'))
  })

  it('the menu button opens a sheet with the same four places, Settings and Sign out; Escape closes it and returns the focus', async () => {
    const { f } = showBar('/db', USERS.user, { area: 'Database' })
    await settled(f)
    await screen.findByRole('link', { name: 'Settings' })
    const btn = screen.getByRole('button', { name: 'Menu' })
    expect(btn.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(btn)
    const sheet = screen.getByRole('navigation', { name: 'Menu' })
    expect(screen.getByRole('button', { name: 'Close the menu', expanded: true }).getAttribute('aria-controls')).toBe(sheet.id)
    expect(within(sheet).getAllByRole('link').map((l) => l.textContent)).toEqual(['Home', 'Database', 'Calculator', 'Docs', 'Settings'])
    expect(within(sheet).getByRole('link', { name: 'Database' }).getAttribute('aria-current')).toBe('page')
    expect(within(sheet).getByRole('button', { name: 'Sign out' })).toBeTruthy()
    expect(within(sheet).getByRole('radiogroup', { name: 'Colour theme' })).toBeTruthy()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('navigation', { name: 'Menu' })).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Menu' }))
  })

  it('the sheet closes when a link in it is followed', async () => {
    const { f } = showBar('/db', USERS.user, { area: 'Database' })
    await settled(f)
    fireEvent.click(screen.getByRole('button', { name: 'Menu' }))
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Menu' })).getByRole('link', { name: 'Docs' }))
    expect(screen.getByTestId('where').textContent).toBe('/docs')
    expect(screen.queryByRole('navigation', { name: 'Menu' })).toBeNull()
  })

  it('signing out from the sheet leaves a private page for the sign-in page, and stays on a public one', async () => {
    const priv = showBar('/db/query', USERS.user, { area: 'Database' })
    await settled(priv.f)
    await screen.findByRole('link', { name: 'Settings' })
    fireEvent.click(screen.getByRole('button', { name: 'Menu' }))
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Menu' })).getByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/login'))
    expect(callsTo(priv.f, 'POST /auth/logout')).toHaveLength(1)
    priv.view.unmount()

    const pub = showBar('/docs/methodology', USERS.user, { area: 'Docs' })
    await settled(pub.f)
    await screen.findByRole('link', { name: 'Settings' })
    fireEvent.click(screen.getByRole('button', { name: 'Menu' }))
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Menu' })).getByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(callsTo(pub.f, 'POST /auth/logout')).toHaveLength(1))
    await screen.findByRole('link', { name: 'Sign in' })
    expect(screen.getByTestId('where').textContent).toBe('/docs/methodology')
  })

  it('signed out, the sheet offers Sign in instead', async () => {
    const { f } = showBar('/docs', null, { area: 'Docs' })
    await settled(f)
    fireEvent.click(screen.getByRole('button', { name: 'Menu' }))
    const sheet = screen.getByRole('navigation', { name: 'Menu' })
    expect(within(sheet).getByRole('link', { name: 'Sign in' }).getAttribute('href')).toBe('/login?next=%2Fdocs')
    expect(within(sheet).queryByRole('link', { name: 'Settings' })).toBeNull()
    expect(within(sheet).queryByRole('button', { name: 'Sign out' })).toBeNull()
  })

  describe('with a ResizeObserver', () => {
    afterEach(() => { vi.unstubAllGlobals() })
    it('publishes its real height as --top-offset for sticky side lists, and takes it back when it goes', async () => {
      vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} unobserve() {} })
      const { f, view } = showBar('/db', USERS.guest, { area: 'Database' })
      await settled(f)
      expect(document.documentElement.style.getPropertyValue('--top-offset')).toMatch(/^\d+px$/)
      view.unmount()
      expect(document.documentElement.style.getPropertyValue('--top-offset')).toBe('')
    })
    it('an overlay bar (the landing hero) publishes nothing: the page runs under it', async () => {
      vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} unobserve() {} })
      const { f } = showBar('/', null, { skin: 'night', overlay: true })
      await settled(f)
      expect(document.documentElement.style.getPropertyValue('--top-offset')).toBe('')
    })
  })
})

describe('ErrorBoundary', () => {
  function Bomb({ on }: { on: boolean }): React.ReactNode {
    if (on) throw new Error('boom')
    return <p>the page</p>
  }
  const quiet = () => vi.spyOn(console, 'error').mockImplementation(() => {})

  it('replaces a screen that fails with a calm card and a way forward, not a blank page', () => {
    const log = quiet()
    render(<ErrorBoundary><Bomb on /></ErrorBoundary>)
    const card = screen.getByRole('alert')
    expect(within(card).getByRole('heading', { level: 1 }).textContent).toBe('Something went wrong on this page')
    expect(within(card).getByRole('button', { name: 'Reload the page' })).toBeTruthy()
    expect(within(card).getByRole('link', { name: 'Back to the start' }).getAttribute('href')).toBe('/')
    expect(card.textContent).not.toContain('boom')
    expect(card.className).toBe('state-page')
    log.mockRestore()
  })

  it('names what failed, and fills the screen with the brand when it is the outermost one', () => {
    const log = quiet()
    render(<ErrorBoundary what="documentation" full><Bomb on /></ErrorBoundary>)
    const card = screen.getByRole('alert')
    expect(within(card).getByRole('heading', { level: 1 }).textContent).toBe('The documentation could not be opened')
    expect(card.className).toBe('state-page state-page--full')
    expect(card.querySelector('.brand')?.textContent).toBe('BharatLCA')
    log.mockRestore()
  })

  it('clears itself when the person moves to another page', () => {
    const log = quiet()
    function Pages() {
      const { pathname } = useLocation()
      const go = useNavigate()
      return (
        <>
          <button type="button" onClick={() => go('/fine')}>go</button>
          <ErrorBoundary resetKey={pathname}><Bomb on={pathname === '/broken'} /></ErrorBoundary>
        </>
      )
    }
    render(<MemoryRouter initialEntries={['/broken']}><Pages /></MemoryRouter>)
    expect(screen.getByRole('alert')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'go' }))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('the page')).toBeTruthy()
    log.mockRestore()
  })

  it('stays up while the same page keeps failing', () => {
    const log = quiet()
    function Again() {
      const [n, setN] = useState(0)
      return <><button type="button" onClick={() => setN(n + 1)}>again {n}</button><ErrorBoundary resetKey="same"><Bomb on /></ErrorBoundary></>
    }
    render(<Again />)
    fireEvent.click(screen.getByRole('button', { name: 'again 0' }))
    expect(screen.getByRole('alert')).toBeTruthy()
    log.mockRestore()
  })

  it('catches a screen whose code could not be downloaded twice (lazyPage reloads once first)', async () => {
    const log = quiet()
    sessionStorage.setItem('bharatlca-broken-reload', '1')          // this tab already reloaded once for it
    const Broken = lazyPage('broken', () => Promise.reject(new Error('Failed to fetch dynamically imported module')))
    render(<ErrorBoundary what="database"><Broken /></ErrorBoundary>)
    expect((await screen.findByRole('heading', { level: 1 })).textContent).toBe('The database could not be opened')
    sessionStorage.clear()
    log.mockRestore()
  })
})

describe('whole-page states', () => {
  const page = (ui: React.ReactNode, at = '/somewhere/odd?x=1') => render(<MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter>)

  it('NotFound says so plainly, names the tab, and offers ways forward', () => {
    page(<NotFound />)
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('That page could not be found')
    expect(document.title).toBe('Page not found · BharatLCA')
    expect(screen.getAllByRole('link').map((l) => `${l.textContent} ${l.getAttribute('href')}`))
      .toEqual(['Go to the home page /', 'Open the database /db', 'Read the docs /docs'])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('NotFound inside an area offers that area’s own way back', () => {
    page(<NotFound backTo="/db" backLabel="Go to the database home" />)
    expect(screen.getAllByRole('link').map((l) => `${l.textContent} ${l.getAttribute('href')}`)).toEqual(['Go to the database home /db'])
  })

  it.each([
    ['guest', 'editor', 'Read & write access needed', /looking around as a guest.*needs an account with read & write access/],
    ['user', 'editor', 'Read & write access needed', /can read everything\. This page adds data/],
    ['editor', 'admin', 'Admins only', /can read everything and add data\. This page makes changes for everyone/],
  ] as const)('NotAllowed tells a %s why a page for an %s is closed', (role, needs, title, why) => {
    page(<NotAllowed needs={needs} role={role} />, '/db/add?table=process')
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe(title)
    expect(document.title).toBe(`${title} · BharatLCA`)
    expect(document.body.textContent).toMatch(why)
    const signIn = screen.queryByRole('link', { name: 'Sign in with an account' })
    if (role === 'guest') expect(signIn?.getAttribute('href')).toBe('/login?next=%2Fdb%2Fadd%3Ftable%3Dprocess&reason=denied')
    else expect(signIn).toBeNull()
    expect(screen.getByRole('link', { name: 'Back to the database' }).getAttribute('href')).toBe('/db')
  })

  it.each([
    ['/tools/review', 'Back to the calculator', '/tools'],
    ['/settings/users', 'Back to settings', '/settings'],
    ['/somewhere', 'Go to the home page', '/'],
  ])('NotAllowed at %s offers the way back to that area', (path, label, href) => {
    page(<NotAllowed needs="admin" role="user" />, path)
    expect(screen.getByRole('link', { name: label }).getAttribute('href')).toBe(href)
    expect(screen.queryByRole('link', { name: 'Back to the database' })).toBeNull()
  })

  it('Unreachable is not a sign-out: it says the person is still signed in and tries again on request', async () => {
    let done: () => void = () => {}
    const retry = vi.fn(() => new Promise<void>((r) => { done = r }))
    page(<Unreachable onRetry={retry} full />)
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('We cannot reach the server right now')
    expect(document.title).toBe('Cannot reach the server · BharatLCA')
    expect(screen.getByRole('status').textContent).toMatch(/still signed in/)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(retry).toHaveBeenCalledOnce()
    const busy = screen.getByRole('button', { name: 'Trying…' })
    expect(busy.getAttribute('aria-busy')).toBe('true')
    fireEvent.click(busy)
    expect(retry).toHaveBeenCalledOnce()
    await act(async () => { done() })
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Read the docs meanwhile' }).getAttribute('href')).toBe('/docs')
  })
})
