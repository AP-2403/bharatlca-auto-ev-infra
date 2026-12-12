import type { ReactNode } from 'react'
import { accessLabel, accessOf, roleName } from '../auth/access'
import { cx } from './cx'

export type BadgeTone = 'plain' | 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'info'

/** A small pill for a state or a kind: "Approved", "Stand-in data", "12". Words carry the meaning; colour helps. */
export function Badge({ tone = 'neutral', upper, className, children }: { tone?: BadgeTone; upper?: boolean; className?: string; children: ReactNode }) {
  return <span className={cx('badge', tone !== 'plain' && `badge--${tone}`, upper && 'badge--upper', className)}>{children}</span>
}

/** What a person may do, from the one role table (auth/access.ts). By default the access line ("Read & write
 *  access"); `short` gives the short name ("Read & write") for tables and lists. */
export function RoleBadge({ role, short, className }: { role: string | null | undefined; short?: boolean; className?: string }) {
  const level = accessOf(role)
  return <span className={cx('badge badge--dot', className)} data-role={level}>{short ? roleName(level) : accessLabel(level)}</span>
}
