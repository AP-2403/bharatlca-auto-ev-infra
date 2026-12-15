// @vitest-environment jsdom
// Submissions: the "Published" confirmation outlives the reload after a release, the synthetic flag shows for
// every kind, and on a narrow screen the opened submission is scrolled into view.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { type Routes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import DbPending from './DbPending'

const sub = (id: number, status: string, kind = 'process', extra = {}) => ({
  id, kind, status, submitter: 'other@example.org', reviewer: status === 'approved' ? USERS.admin.email : null,
  created_at: '2026-12-01T10:00:00+00:00', checks: [], steps: [], ...extra,
})

function renderPending(at: string, api: Routes, user: unknown = USERS.admin) {
  const f = mockApi({ 'GET /auth/me': { user }, 'GET /auth/config': CONFIG, ...api })
  render(<MemoryRouter initialEntries={[at]}><AuthProvider><main id="main" tabIndex={-1}><DbPending /></main></AuthProvider></MemoryRouter>)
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
    expect(document.activeElement).toBe(screen.getByRole('main'))   // not dropped to the top of the document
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

  it('asks the reviewer for a note before approving a submission a check has flagged (A-C-10)', async () => {
    narrow(false)
    const checks = [
      { check: 'schema', passed: true },
      { check: 'outlier', passed: false, severity: 'flag', message: 'process p exchange 0 (co2-fossil-air): 17.05 kg per kg: more than twice the highest.' },
    ]
    const flagged = sub(5, 'checks_passed', 'process', { checks, dq_proposed: 2.4, payload: {} })
    renderPending('/db/pending?open=5', { 'GET /contribute': [flagged], 'GET /releases': [], 'GET /contribute/5/payload': flagged })
    expect(await screen.findByText('Nothing refused. 1 check asks the reviewer for a note')).toBeTruthy()
    expect(screen.getByText('Compared with earlier values')).toBeTruthy()
    const approve = screen.getByRole('button', { name: 'Approve' }) as HTMLButtonElement
    expect(approve.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText(/Note \(needed\)/), { target: { value: 'A different plant; checked with the sender.' } })
    expect(approve.disabled).toBe(false)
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

  it('shows an editor their own submissions and where each is, with no decisions and no publishing', async () => {
    narrow(false)
    const f = renderPending('/db/pending?open=5', {
      'GET /contribute': [sub(5, 'checks_passed', 'process', { submitter: 'Esha Editor (#3)' }), sub(6, 'approved', 'grid', { submitter: 'Esha Editor (#3)' })],
      'GET /releases': [],
      'GET /contribute/5': sub(5, 'checks_passed', 'process', { submitter: 'Esha Editor (#3)' }),
    }, USERS.editor)
    expect(await screen.findByText(/The datasets you sent through Add data/)).toBeTruthy()
    expect(await screen.findByText('An admin reviews this next. You will see the decision here.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Publish a release…' })).toBeNull()
    // the template itself stays with admins (A-DB-02)
    expect(callsTo(f, 'GET /contribute/5/payload')).toHaveLength(0)
    expect(screen.queryByRole('heading', { name: 'What is in it' })).toBeNull()
  })

  it('shows an editor only their own submissions, not other people\'s published ones', async () => {
    narrow(false)
    renderPending('/db/pending', {
      'GET /contribute': [
        sub(7, 'released', 'grid', { submitter: 'Asha Admin (#1)', release_version: 'v1.0.2' }),
        sub(8, 'approved', 'process', { submitter: 'Ola Other (#9)' }),
        sub(5, 'checks_passed', 'process', { submitter: 'Esha Editor (#3)' }),
      ],
      'GET /releases': [],
    }, USERS.editor)
    expect(await screen.findByText(/#5 Process/)).toBeTruthy()
    expect(screen.queryByText(/#7 /)).toBeNull()
    expect(screen.queryByText(/#8 /)).toBeNull()
    const all = screen.getByRole('radio', { name: /^All/ })
    expect(all.textContent).toContain('1')
    expect(screen.getByRole('radio', { name: /^Published/ }).textContent).toContain('0')
  })

  it('tells an editor they have sent nothing yet, even when others have published', async () => {
    renderPending('/db/pending', {
      'GET /contribute': [sub(7, 'released', 'grid', { submitter: 'Asha Admin (#1)', release_version: 'v1.0.2' })],
      'GET /releases': [],
    }, USERS.editor)
    expect(await screen.findByText(/You have not sent anything yet/)).toBeTruthy()
  })
})
