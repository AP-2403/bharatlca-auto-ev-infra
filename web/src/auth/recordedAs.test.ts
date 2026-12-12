import { describe, expect, it } from 'vitest'
import { isMine, recordedAs } from './recordedAs'

describe('recordedAs', () => {
  it('names the account by display name and number, never the email', () => {
    expect(recordedAs({ id: 12, name: 'Asha  Admin' })).toBe('Asha Admin (#12)')
    expect(recordedAs({ id: 3, name: 'asha@example.org' })).toBe('account (#3)')
    expect(recordedAs({ id: 3, name: '' })).toBe('account (#3)')
    expect(recordedAs({ id: null, name: 'Guest' })).toBe('')
  })

  it('knows its own submissions by account number, also after a rename', () => {
    expect(isMine({ id: 12, name: 'New name' }, 'Asha Admin (#12)')).toBe(true)
    expect(isMine({ id: 12, name: 'Asha Admin' }, 'Asha Admin (#13)')).toBe(false)
    expect(isMine({ id: 12, name: 'Asha Admin' }, null)).toBe(false)
  })
})
