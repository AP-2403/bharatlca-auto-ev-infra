// @vitest-environment jsdom
// Review queue (/tools/review): sending a ready company-year for its second review happens once, not once per press;
// the assisted review fills in what the rules suggest, explains it, answers questions and approves only on a press.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import Review from './Review'

describe('Review', () => {
  it('"Send for second review" sends a company-year once, then shows the submission instead of the button', async () => {
    const f = mockApi({
      'GET /auth/me': { user: USERS.admin }, 'GET /auth/config': CONFIG,
      'GET /review/queue': [], 'GET /review/runs': [],
      'GET /review/ready': [{ entity: 'Acme Steel', period: 'FY2024', source_id: 'S-1', quantities: ['scope1'], ready: true, submission: null }],
      'POST /review/contribute': { id: 42, kind: 'process', status: 'checks_passed', checks: [], steps: [] },
    })
    render(<MemoryRouter><AuthProvider><Review /></AuthProvider></MemoryRouter>)
    const button = await screen.findByRole('button', { name: 'Send for second review' })
    await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(button)
    expect(await screen.findByText('Sent as submission 42')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Send for second review' })).toBeNull()
    expect(callsTo(f, 'POST /review/contribute')).toHaveLength(1)
  })

  it('a company-year the API says is already sent shows its open submission and no button (also after a reload)', async () => {
    const f = mockApi({
      'GET /auth/me': { user: USERS.admin }, 'GET /auth/config': CONFIG,
      'GET /review/queue': [], 'GET /review/runs': [],
      'GET /review/ready': [{ entity: 'Acme Steel', period: 'FY2024', source_id: 'S-1', quantities: ['scope1'], ready: true, submission: 7 }],
    })
    render(<MemoryRouter><AuthProvider><Review /></AuthProvider></MemoryRouter>)
    expect(await screen.findByText('Sent as submission 7')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Send for second review' })).toBeNull()
    expect(callsTo(f, 'POST /review/contribute')).toHaveLength(0)
  })

  const CHECKS = [{ check: 'unit', passed: true, message: 'GJ -> GJ x 1', severity: 'hard' }, { check: 'triangulation', passed: false, message: 'single source', severity: 'flag' }]
  const item = (id: number, value: number) => ({
    id, source_id: 'S-1', doc_sha256: 'ab'.repeat(32), page: '37', table_ref: 'BRSR P6 Q1', model_version: 'm', checks: CHECKS, status: 'pending', hard_failed: false, flagged: true,
    extracted: { entity: 'Acme Motors', quantity: 'energy_total', period: '2025-26', value, unit: 'GJ', quoted_span: 'Total energy consumed 17,15,774', extractor: 'gemini' },
  })
  const assist = (id: number, decision: string) => ({
    id, decision, decision_label: decision, summary: decision === 'approve' ? 'All blocking checks passed.' : 'The two readings differ.', reasons: [decision === 'approve' ? 'Every blocking check passed.' : 'The two readings of the page differ.'],
    pedigree: decision === 'approve' ? { reliability: 2, completeness: 2, temporal: 1, geographic: 1, technological: 2 } : null,
    scores: [['reliability', 2], ['completeness', 2], ['temporal', 1], ['geographic', 1], ['technological', 2]].map(([key, score]) => ({ key, score, why: `why ${String(key)}` })),
    note: decision === 'approve' ? 'Assisted review: single source.' : null,
    explanation: { read: 'Acme Motors reports total energy on page 37.', checks: [{ check: 'unit', meaning: 'The printed unit converts to the standard unit.', result: 'passed', detail: '' }], limits: 'The decision is yours.' },
  })
  const base = { 'GET /auth/me': { user: USERS.admin }, 'GET /auth/config': CONFIG, 'GET /review/runs': [], 'GET /review/ready': [] }

  it('an opened value shows its number in full, the suggestion with its reasons, and a form filled with the suggested scores', async () => {
    const f = mockApi({
      ...base, 'GET /review/queue': [item(5, 1715774)], 'GET /review/5/questions': [],
      'POST /review/assist': { assistant: false, items: [assist(5, 'approve')] },
      'POST /review/5/decision': { ...item(5, 1715774), status: 'approved' },
    })
    render(<MemoryRouter><AuthProvider><Review /></AuthProvider></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: 'Open Acme Motors, Total energy' }))
    expect(await screen.findByText('Every blocking check passed.')).toBeTruthy()
    expect(screen.getByText(/17,15,774 GJ · page 37/)).toBeTruthy()                    // not rounded to 17,15,770
    expect(screen.getByText('The printed unit converts to the standard unit.')).toBeTruthy()
    expect((screen.getByLabelText('Reliability') as HTMLSelectElement).value).toBe('2')
    expect((screen.getByLabelText('Note') as HTMLInputElement).value).toBe('Assisted review: single source.')
    expect(screen.getByText(/question assistant is not set up/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Reliability'), { target: { value: '1' } })      // the reviewer may change a score
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(callsTo(f, 'POST /review/5/decision')).toHaveLength(1))
    expect(callsTo(f, 'POST /review/5/decision')[0].body).toEqual({
      decision: 'approve', note: 'Assisted review: single source.',
      pedigree: { reliability: 1, completeness: 2, temporal: 1, geographic: 1, technological: 2 },
    })
  })

  it('a question gets an answer, and a proposed change reaches the form only when the reviewer uses it', async () => {
    const f = mockApi({
      ...base, 'GET /review/queue': [item(5, 1715774)], 'GET /review/5/questions': [],
      'POST /review/assist': { assistant: true, items: [assist(5, 'approve')] },
      'POST /review/5/ask': { question: 'Is it assured?', answer: 'Yes, the page says so.', verdict: 'reviewer_right', change: { pedigree: { reliability: 1 } }, at: '2026-12-14T10:00:00Z' },
    })
    render(<MemoryRouter><AuthProvider><Review /></AuthProvider></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: 'Open Acme Motors, Total energy' }))
    fireEvent.change(await screen.findByLabelText('Your question'), { target: { value: 'Is it assured?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/Yes, the page says so\./)).toBeTruthy()
    expect(screen.getByText('You are right')).toBeTruthy()
    expect(callsTo(f, 'POST /review/5/ask')[0].body).toEqual({ question: 'Is it assured?' })
    expect((screen.getByLabelText('Reliability') as HTMLSelectElement).value).toBe('2')     // an answer changes nothing
    fireEvent.click(screen.getByRole('button', { name: 'Use this' }))
    expect((screen.getByLabelText('Reliability') as HTMLSelectElement).value).toBe('1')
  })

  it('"Prepare review" lists the suggestions; one confirmed press approves only the suggested values', async () => {
    const f = mockApi({
      ...base, 'GET /review/queue': [item(5, 10), item(6, 20)],
      'POST /review/assist': { assistant: false, items: [assist(5, 'approve'), assist(6, 'hold')] },
      'POST /review/assist/approve': { approved: [5], held: [] },
    })
    render(<MemoryRouter><AuthProvider><Review /></AuthProvider></MemoryRouter>)
    const prepare = await screen.findByRole('button', { name: /^Prepare review/ })
    expect((prepare as HTMLButtonElement).disabled).toBe(true)                             // nothing chosen yet
    fireEvent.click(screen.getByRole('button', { name: 'Select all 2' }))
    fireEvent.click(screen.getByRole('button', { name: 'Prepare review (2)' }))
    expect(await screen.findByText('The two readings differ.')).toBeTruthy()
    expect(callsTo(f, 'POST /review/assist')[0].body).toEqual({ ids: [5, 6] })
    fireEvent.click(screen.getByRole('button', { name: 'Approve the 1 suggested value' }))
    expect(callsTo(f, 'POST /review/assist/approve')).toHaveLength(0)                      // asks once more first
    fireEvent.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(await screen.findByText(/1 value approved as/)).toBeTruthy()
    expect(callsTo(f, 'POST /review/assist/approve')[0].body).toEqual({ ids: [5] })
  })

  it('"Select all" then "Approve selected" approves in one confirmed step and says how many were held back', async () => {
    const f = mockApi({
      ...base, 'GET /review/queue': [item(5, 10), item(6, 20)],
      'POST /review/assist/approve': { approved: [5], held: [{ id: 6, why: 'The two readings differ.' }] },
    })
    render(<MemoryRouter><AuthProvider><Review /></AuthProvider></MemoryRouter>)
    const all = await screen.findByLabelText('Select all waiting values')
    expect((screen.getByRole('button', { name: 'Approve selected' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(all)                                                                   // the box in the table's heading
    expect(screen.getAllByLabelText('Select Acme Motors, Total energy, 2025-26').map((b) => (b as HTMLInputElement).checked)).toEqual([true, true])
    fireEvent.click(screen.getByRole('button', { name: 'Approve selected (2)' }))
    expect(callsTo(f, 'POST /review/assist/approve')).toHaveLength(0)                      // asks once more first
    fireEvent.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(await screen.findByText(/1 value approved as .* 1 value held back/)).toBeTruthy()
    expect(callsTo(f, 'POST /review/assist/approve')[0].body).toEqual({ ids: [5, 6] })
  })
})
