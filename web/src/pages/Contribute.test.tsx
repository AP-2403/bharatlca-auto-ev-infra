// @vitest-environment jsdom
// Contribute (/tools/contribute) is open to read & write access (A-AUTH-08): an editor uploads templates, stores
// supplier-vault values and follows their own submissions; approving, sending a vault average to the checks and
// publishing a release stay with admins, as the API requires.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { type Routes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'

const sub = (id: number, status: string, submitter: string) => ({
  id, kind: 'process', status, submitter, reviewer: null, created_at: '2026-12-01T10:00:00+00:00', checks: [], steps: [],
  release_version: status === 'released' ? 'v1.0.2' : null,
})
const AGG = { key: 'steel|kg|gwp100_kg_co2e|2025', product: 'steel', product_unit: 'kg', metric: 'gwp100_kg_co2e', year: 2025, n_contributors: 6, publishable: true, mean: 2.1, cv: 0.1 }

beforeEach(() => {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} }))
})

function openAs(user: unknown, extra: Routes = {}, at = '/tools/contribute') {
  window.history.replaceState(null, '', at)
  const f = mockApi({
    'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' },
    'GET /quality/summary': { n_processes: 1, n_exchanges: 1, synthetic_count: 0 },
    'GET /contribute': [sub(5, 'checks_passed', 'Esha Editor (#3)'), sub(7, 'released', 'Asha Admin (#1)')],
    'GET /releases': [], 'GET /vault/aggregates': [AGG], ...extra,
  })
  render(<App />)
  return f
}

describe('Contribute', () => {
  it('opens for an editor, with a nav link, the vault form and only their own submissions', async () => {
    const f = openAs(USERS.editor, {
      'POST /vault/entries': { status: 201, body: { receipt: 41, received_at: '2026-12-12T09:00:00Z' } },
    })
    expect(await screen.findByRole('heading', { name: 'Add data (templates)', level: 1 })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Add data (templates)' })).toBeTruthy()
    expect(screen.queryByText('Admins only')).toBeNull()
    const mine = (await screen.findByRole('region', { name: 'Your submissions' }))
    await waitFor(() => expect(within(mine).getAllByRole('row')).toHaveLength(2))   // the header and number 5
    expect(within(mine).queryByText('Asha Admin (#1)')).toBeNull()
    // admin-only controls are not offered
    expect(screen.queryByRole('button', { name: 'Send to checks' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Step 5. Publish a release' })).toBeNull()
    // the vault form works for an editor
    fireEvent.change(screen.getByLabelText('Company'), { target: { value: 'Acme Steel' } })
    fireEvent.change(screen.getByLabelText('Value'), { target: { value: '2.3' } })
    fireEvent.click(screen.getByRole('button', { name: 'Store in vault' }))
    expect(await screen.findByText(/Stored \(receipt 41\)/)).toBeTruthy()
    expect(callsTo(f, 'POST /vault/entries')).toHaveLength(1)
  })

  it('an editor opening their submission awaiting review sees no Approve or Reject', async () => {
    openAs(USERS.editor, { 'GET /contribute/5': sub(5, 'checks_passed', 'Esha Editor (#3)') }, '/tools/contribute?open=5')
    expect(await screen.findByText('An admin reviews this next. You will see the decision here.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
  })

  it('an admin still sees every submission, Send to checks and Publish release', async () => {
    openAs(USERS.admin)
    expect(await screen.findByRole('heading', { name: 'Submissions' })).toBeTruthy()
    expect(await screen.findByRole('button', { name: 'Send to checks' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Step 5. Publish a release' })).toBeTruthy()
    expect(await screen.findByText('Asha Admin (#1)')).toBeTruthy()
  })

  it('stays closed to a read-only account', async () => {
    const f = openAs(USERS.user)
    expect(await screen.findByRole('heading', { name: 'Read & write access needed' })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Add data (templates)' })).toBeNull()
    expect(callsTo(f, 'GET /contribute')).toHaveLength(0)
  })
})
