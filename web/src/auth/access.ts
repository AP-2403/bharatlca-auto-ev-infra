// What a signed-in person may do, in the same words everywhere (account menu, sign-in page, landing page), so the
// wording cannot drift between screens. The API enforces the same rule (api/auth.py): guest and user read, admin
// also writes.

export type Access = 'guest' | 'user' | 'admin'

const LABEL: Record<Access, string> = {
  guest: 'Guest · read-only access',
  user: 'Read-only access',
  admin: 'Full access (admin)',
}

/** The role as one of the three known levels; anything unknown is treated as read-only. */
export function accessOf(role: string | null | undefined): Access {
  return role === 'guest' || role === 'admin' ? role : 'user'
}

/** "Guest · read-only access", "Read-only access" or "Full access (admin)". */
export function accessLabel(role: string | null | undefined): string {
  return LABEL[accessOf(role)]
}

/** The name to show for a signed-in person. */
export function displayName(user: { role: string; name?: string | null; email?: string | null }): string {
  return user.role === 'guest' ? 'Guest' : user.name || user.email || 'Account'
}
