// What a signed-in person may do, in the same words everywhere (top bar, account menu, sign-in page, settings,
// lists of people), so the wording cannot drift between screens. ONE table: ROLES. The API enforces the same rule
// (api/auth.py, A-AUTH-08): guest and user read, editor also adds data, admin also approves, publishes and
// administers. The stored role names (guest, user, editor, admin) never appear on screen.

export type Access = 'guest' | 'user' | 'editor' | 'admin'

export type RoleWords = {
  /** the short name, for tables, pickers and lists: "Read & write" */
  short: string
  /** the access line, for the badge next to a person: "Read & write access" */
  access: string
  /** one sentence saying what this level can do, addressed to the person */
  can: string
}

export const ROLES: Record<Access, RoleWords> = {
  guest: {
    short: 'Guest',
    access: 'Guest · read-only access',
    can: 'You are browsing as a guest. Everything is open to read; nothing can be changed.',
  },
  user: {
    short: 'Read-only',
    access: 'Read-only access',
    can: 'Your account can read everything. Adding data needs read & write access, which an admin can give.',
  },
  editor: {
    short: 'Read & write',
    access: 'Read & write access',
    can: 'Your account can read everything and add data. An admin reviews each addition before it is published.',
  },
  admin: {
    short: 'Admin',
    access: 'Full access (admin)',
    can: 'Your account can read everything, add data, and review and publish it; it also runs the site from Settings.',
  },
}

/** The levels from least to most: each may do everything the one before it may. */
export const ROLE_ORDER: readonly Access[] = ['guest', 'user', 'editor', 'admin']
const RANK: Record<Access, number> = { guest: 0, user: 1, editor: 2, admin: 3 }

/** The role as one of the four known levels; anything unknown is treated as read-only. */
export function accessOf(role: string | null | undefined): Access {
  return role === 'guest' || role === 'editor' || role === 'admin' ? role : 'user'
}

/** Whether `role` may do what `needed` may (guest < user < editor < admin). No role at all may do nothing. */
export function atLeast(role: string | null | undefined, needed: Access): boolean {
  return !!role && RANK[accessOf(role)] >= RANK[needed]
}

/** "Guest · read-only access", "Read-only access", "Read & write access" or "Full access (admin)". */
export function accessLabel(role: string | null | undefined): string {
  return ROLES[accessOf(role)].access
}

/** "Guest", "Read-only", "Read & write" or "Admin". */
export function roleName(role: string | null | undefined): string {
  return ROLES[accessOf(role)].short
}

/** One sentence on what the level can do. */
export function roleCan(role: string | null | undefined): string {
  return ROLES[accessOf(role)].can
}

/** The name to show for a signed-in person. */
export function displayName(user: { role: string; name?: string | null; email?: string | null }): string {
  return user.role === 'guest' ? 'Guest' : user.name || user.email || 'Account'
}
