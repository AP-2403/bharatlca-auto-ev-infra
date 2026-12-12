// @vitest-environment jsdom
// The site banner (site.banner) on app pages, put away for this tab, and the note while read-only maintenance is on.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { CONFIG, mockApi, USERS } from '../test/mockApi'
import SiteBanner from './SiteBanner'
import { refreshBanner } from './siteStatus'

function renderBanner(banner: unknown, user: unknown = USERS.user, config = CONFIG) {
  mockApi({ 'GET /auth/me': { user }, 'GET /auth/config': config, 'GET /site/banner': banner })
  refreshBanner()
  return render(<MemoryRouter><AuthProvider><SiteBanner /></AuthProvider></MemoryRouter>)
}

beforeEach(() => sessionStorage.clear())

describe('SiteBanner', () => {
  it('shows the banner an admin turned on, and puts it away for this tab', async () => {
    renderBanner({ on: true, text: 'Planned maintenance on Saturday.', tone: 'info' })
    expect(await screen.findByText('Planned maintenance on Saturday.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Hide this message' }))
    expect(screen.queryByText('Planned maintenance on Saturday.')).toBeNull()
    expect(sessionStorage.getItem('bharatlca.banner.dismissed')).toBe('Planned maintenance on Saturday.')
  })

  it('hiding the banner moves the focus to the page content, not to the top of the document', async () => {
    const main = document.body.appendChild(Object.assign(document.createElement('main'), { id: 'main', tabIndex: -1 }))
    renderBanner({ on: true, text: 'Planned maintenance on Saturday.', tone: 'info' })
    fireEvent.click(await screen.findByRole('button', { name: 'Hide this message' }))
    expect(document.activeElement).toBe(main)
    main.remove()
  })

  it('a warning is a calm status that says it is a warning, never an alert that interrupts', async () => {
    renderBanner({ on: true, text: 'Read-only from 10:00.', tone: 'warning' })
    expect((await screen.findByRole('status')).textContent).toBe('Warning: Read-only from 10:00.×')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('shows nothing when the banner is off or the API cannot say', async () => {
    const { container } = renderBanner({ on: false, text: 'old text', tone: 'info' })
    await new Promise((r) => setTimeout(r, 20))
    expect(container.textContent).toBe('')
    const again = renderBanner({ network: true })
    await new Promise((r) => setTimeout(r, 20))
    expect(again.container.textContent).toBe('')
  })

  it('tells a signed-in person when the database is in read-only maintenance', async () => {
    renderBanner({ on: false, text: '', tone: 'info' }, USERS.editor, { ...CONFIG, read_only: true })
    await waitFor(() => expect(screen.getByText('The database is in read-only maintenance. Try again later.')).toBeTruthy())
  })

  it('tells an admin that only admins can make changes during maintenance', async () => {
    renderBanner({ on: false, text: '', tone: 'info' }, USERS.admin, { ...CONFIG, read_only: true })
    expect(await screen.findByText(/Only admins can add or change data/)).toBeTruthy()
  })
})
