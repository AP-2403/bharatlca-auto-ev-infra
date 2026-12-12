// @vitest-environment jsdom
// Review queue (/tools/review): sending a ready company-year for its second review happens once, not once per press.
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
})
