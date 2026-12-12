// @vitest-environment jsdom
// Pending changes: the "Published" confirmation outlives the reload after a release, the synthetic flag shows for
// every kind, and on a narrow screen the opened submission is scrolled into view.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { type Routes, CONFIG, mockApi, USERS } from '../test/mockApi'
import DbPending from './DbPending'

const sub = (id: number, status: string, kind = 'process', extra = {}) => ({
  id, kind, status, submitter: 'other@example.org', reviewer: status === 'approved' ? USERS.admin.email : null,
  created_at: '2026-12-01T10:00:00+00:00', checks: [], steps: [], ...extra,
})

function renderPending(at: string, api: Routes) {
  const f = mockApi({ 'GET /auth/me': { user: USERS.admin }, 'GET /auth/config': CONFIG, ...api })
  render(<MemoryRouter initialEntries={[at]}><AuthProvider><DbPending /></AuthProvider></MemoryRouter>)
  return f
}

const narrow = (matches: boolean) => vi.stubGlobal('matchMedia', (q: string) => ({ matches: matches && q.includes('max-width'), media: q, addEventListener() {}, removeEventListener() {} }))
const scrolled = vi.fn()

afterEach(() => { delete (Element.prototype as Partial<Element>).scrollIntoView; scrolled.mockReset() })

describe('DbPending', () => {
  it('keeps the "Published" confirmation after the list reloads, and moves the focus to it', async () => {
    let released = false
    renderPending('/db/pending', {
      'GET /contribute': () => (released ? [sub(5, 'released', 'process', { release_version: 'v1.0.3' }), sub(6, 'released', 'grid', { release_version: 'v1.0.3' })]
        : [sub(5, 'approved'), sub(6, 'approved', 'grid')]),
      'GET /releases': () => (released ? [{ version: 'v1.0.3', submissions: [5, 6] }] : []),
      'POST /releases': () => { released = true; return { version: 'v1.0.3', submissions: [5, 6] } },
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Publish a release…' }))
    fireEvent.click(screen.getByRole('button', { name: 'Publish 2 changes' }))
    // the reload has happened: the approved list is empty and the release is listed
    await screen.findByRole('heading', { name: 'Releases' })
    const note = screen.getByText('Published v1.0.3.').closest('[role="status"]') as HTMLElement
    expect(note.textContent).toContain('2 changes are now in the data the calculator uses.')
    expect(screen.queryByRole('button', { name: 'Publish a release…' })).toBeNull()
    await waitFor(() => expect(document.activeElement).toBe(note))
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByText('Published v1.0.3.')).toBeNull()
  })

  it.each([
    ['bom', { vehicle: { id: 'v1', name: 'Test car', is_synthetic: true, provenance: { source_id: 's' } }, bom: [] }],
    ['grid', { source_id: 's', state_year: [{ state_code: 'MH', year: 2030, scenario: 'baseline', is_synthetic: true }] }],
  ])('tells the reviewer that a %s submission is made-up test data', async (kind, payload) => {
    narrow(false)
    renderPending('/db/pending?open=5', {
      'GET /contribute': [sub(5, 'checks_passed', kind)],
      'GET /releases': [],
      'GET /contribute/5/payload': sub(5, 'checks_passed', kind, { payload }),
    })
    expect(await screen.findByText('yes, made-up test data')).toBeTruthy()
  })

  it.each([[true, 1], [false, 0]])('scrolls the opened submission into view only on a narrow screen (narrow: %s)', async (isNarrow, calls) => {
    narrow(isNarrow)
    Element.prototype.scrollIntoView = scrolled
    renderPending('/db/pending?open=5', {
      'GET /contribute': [sub(5, 'rejected')],
      'GET /releases': [],
      'GET /contribute/5/payload': sub(5, 'rejected', 'process', { payload: {} }),
    })
    const h = await screen.findByRole('heading', { name: '#5 A process' })
    await waitFor(() => expect(document.activeElement).toBe(h))
    expect(scrolled).toHaveBeenCalledTimes(calls)
  })
})
