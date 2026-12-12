// The access wording shared by the account menu, the sign-in page and the landing page.
import { describe, expect, it } from 'vitest'
import { accessLabel, accessOf, atLeast, displayName } from './access'

describe('accessLabel', () => {
  it('names each level plainly', () => {
    expect(accessLabel('guest')).toBe('Guest · read-only access')
    expect(accessLabel('user')).toBe('Read-only access')
    expect(accessLabel('editor')).toBe('Read & write access')
    expect(accessLabel('admin')).toBe('Full access (admin)')
  })

  it('orders the levels guest < user < editor < admin', () => {
    expect(atLeast('editor', 'editor')).toBe(true)
    expect(atLeast('admin', 'editor')).toBe(true)
    expect(atLeast('user', 'editor')).toBe(false)
    expect(atLeast('guest', 'user')).toBe(false)
    expect(atLeast('editor', 'admin')).toBe(false)
    expect(atLeast('owner', 'editor')).toBe(false) // unknown counts as read-only
    expect(atLeast(null, 'guest')).toBe(false)
  })

  it('treats an unknown role as read-only, never as full access', () => {
    expect(accessOf('owner')).toBe('user')
    expect(accessLabel(undefined)).toBe('Read-only access')
  })
})

describe('displayName', () => {
  it('uses the name, then the email, and "Guest" for a guest', () => {
    expect(displayName({ role: 'admin', name: 'Asha', email: 'a@example.org' })).toBe('Asha')
    expect(displayName({ role: 'user', name: '', email: 'r@example.org' })).toBe('r@example.org')
    expect(displayName({ role: 'guest', name: 'Anything', email: null })).toBe('Guest')
  })
})
