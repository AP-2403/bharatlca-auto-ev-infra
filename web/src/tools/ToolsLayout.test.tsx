// @vitest-environment jsdom
// The Calculator's frame: the shared top bar, the list of its pages (only those this person may open), the page
// itself in <main>, and what happens at an address that is not one of its pages.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { NotFound } from '../components'
import { CONFIG, mockApi, USERS } from '../test/mockApi'
import { OLD_TOOL_PATHS, TOOL_PAGES } from './toolPages'
import ToolsLayout from './ToolsLayout'

const SUMMARY = { n_processes: 49, n_exchanges: 1300, synthetic_count: 3 }

function open(at: string, user: unknown, summary: unknown = SUMMARY) {
  mockApi({ 'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' }, 'GET /quality/summary': summary })
  return render(
    <MemoryRouter initialEntries={[at]}>
      <AuthProvider>
        <Routes>
          <Route path="/tools" element={<ToolsLayout />}>
            <Route index element={<h1>Assess page</h1>} />
            <Route path="compare" element={<h1>Compare page</h1>} />
            <Route path="*" element={<NotFound backTo="/tools" backLabel="Go to the calculator" />} />
          </Route>
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  )
}
const side = () => screen.getByRole('navigation', { name: 'Calculator pages' })
const listed = () => within(side()).getAllByRole('link').map((l) => l.textContent)

describe('the calculator frame', () => {
  it('is the shared top bar with "Calculator" marked, the page list, and the page in <main id="main">', async () => {
    open('/tools/compare', USERS.guest)
    await screen.findByRole('button', { name: /Account menu/ })
    expect(screen.getByRole('link', { name: 'BharatLCA Calculator: home page' })).toBeTruthy()
    const current = within(screen.getByRole('navigation', { name: 'Site' })).getAllByRole('link').filter((l) => l.getAttribute('aria-current'))
    expect(current.map((l) => l.textContent)).toEqual(['Calculator'])
    const main = screen.getByRole('main')
    expect(main.id).toBe('main')
    expect(main.tabIndex).toBe(-1)
    expect(within(main).getByRole('heading', { name: 'Compare page' })).toBeTruthy()
    expect(within(side()).getByRole('link', { name: 'Compare' }).getAttribute('aria-current')).toBe('page')
    expect(within(side()).getByRole('link', { name: 'Assess' }).hasAttribute('aria-current')).toBe(false)
    expect(screen.getByRole('link', { name: 'Skip to the page' }).getAttribute('href')).toBe('#main')
  })

  it.each([
    ['guest', USERS.guest, []],
    ['user', USERS.user, []],
    ['editor', USERS.editor, ['Add data (templates)']],
    ['admin', USERS.admin, ['Add data (templates)', 'Review queue']],
  ] as const)('lists for a %s only the pages they may open', async (_role, user, extra) => {
    open('/tools', user)
    await screen.findByRole('button', { name: /Account menu/ })
    const everyone = ['Assess', 'Compare', 'Battery', 'Scenarios', 'State map', 'Data quality', 'Provenance', 'About']
    await waitFor(() => expect(listed().sort()).toEqual([...everyone, ...extra].sort()))
    expect(within(side()).getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['Calculator', 'More'])
    // the same pages in the one menu a narrow screen shows, named after the current page
    const menu = within(side()).getByRole('button', { name: 'Go to: Assess' })
    fireEvent.click(menu)
    await waitFor(() => expect(menu.getAttribute('aria-expanded')).toBe('true'))
    const panel = document.getElementById(menu.getAttribute('aria-controls') ?? '') as HTMLElement
    expect(within(panel).getAllByRole('link').map((l) => l.textContent).sort()).toEqual([...everyone, ...extra].sort())
  })

  it('says how much data the calculator has, with synthetic processes named as such (the brief labels synthetic data everywhere)', async () => {
    open('/tools', USERS.guest)
    const line = await within(side()).findByRole('status')
    expect(line.textContent).toBe('49 processes · 1,300 exchanges · 3 synthetic')
  })

  it('says nothing under the list when the figures cannot be read', async () => {
    open('/tools', USERS.guest, { status: 503, body: { message: 'Database not reachable.' } })
    await screen.findByRole('button', { name: /Account menu/ })
    await waitFor(() => expect(within(side()).queryByRole('status')).toBeNull())
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('an address that is not one of its pages says so inside the frame, with the way back', async () => {
    open('/tools/nothing-here', USERS.guest)
    await screen.findByRole('button', { name: /Account menu/ })
    expect(within(screen.getByRole('main')).getByRole('heading', { level: 1 }).textContent).toBe('That page could not be found')
    expect(screen.getByRole('link', { name: 'Go to the calculator' }).getAttribute('href')).toBe('/tools')
    expect(side()).toBeTruthy()
  })
})

describe('the list of calculator pages', () => {
  it('has one address and one name per page, all under /tools', () => {
    const paths = TOOL_PAGES.map((p) => p.path), labels = TOOL_PAGES.map((p) => p.label)
    expect(new Set(paths).size).toBe(paths.length)
    expect(new Set(labels).size).toBe(labels.length)
    expect(paths.every((p) => p === '/tools' || p.startsWith('/tools/'))).toBe(true)
    expect(paths[0]).toBe('/tools')
  })

  it('still answers every address from before the move under /tools', () => {
    expect([...OLD_TOOL_PATHS].sort()).toEqual(['about', 'battery', 'compare', 'contribute', 'map', 'provenance', 'quality', 'review', 'scenarios'])
  })
})
