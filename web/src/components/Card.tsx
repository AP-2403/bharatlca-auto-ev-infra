import { useId, type ReactNode } from 'react'
import { fmtNum } from '../lib/format'
import { cx } from './cx'

/** A titled block of a page. The title is the card's heading (h2 unless `level` says h3), and names the section
 *  for screen readers. `actions` sit to the right of the title; `tone="danger"` is for things that delete. */
export function Card({ title, intro, actions, tone, flat, enter, level = 2, id, className, children }: {
  title?: ReactNode; intro?: ReactNode; actions?: ReactNode; tone?: 'danger'; flat?: boolean; enter?: boolean; level?: 2 | 3
  id?: string; className?: string; children?: ReactNode
}) {
  const auto = useId()
  const hid = `${id ?? auto}-h`
  const H = level === 3 ? 'h3' : 'h2'
  const cls = cx('card', tone === 'danger' && 'card--danger', flat && 'card--flat', enter && 'card--enter', className)
  if (!title) return <div className={cls} id={id}>{children}</div>
  return (
    <section className={cls} id={id} aria-labelledby={hid}>
      <header className="card__head">
        <div>
          <H className="card__title" id={hid}>{title}</H>
          {intro && <p className="card__intro">{intro}</p>}
        </div>
        {actions && <div className="card__actions">{actions}</div>}
      </header>
      <div className="card__body">{children}</div>
    </section>
  )
}

/** One figure with its label: a count on a home page, a headline result. A number is formatted for the person
 *  (lib/format.ts); text is shown as given. */
export function Stat({ label, value, unit, note, size, digits = 0, className }: {
  label: ReactNode; value: number | string | null | undefined; unit?: string; note?: ReactNode; size?: 'lg'; digits?: number; className?: string
}) {
  const shown = typeof value === 'string' ? value : fmtNum(value, digits)
  return (
    <div className={cx('stat', size === 'lg' && 'stat--lg', className)}>
      <span className="stat__value">{shown}{unit && <span className="stat__unit">{unit}</span>}</span>
      <span className="stat__label">{label}</span>
      {note && <span className="stat__note">{note}</span>}
    </div>
  )
}

/** Details behind a click: `summary` is always visible, the rest opens under it. */
export function Disclosure({ summary, defaultOpen, className, children }: { summary: ReactNode; defaultOpen?: boolean; className?: string; children: ReactNode }) {
  return (
    <details className={cx('disclosure', className)} open={defaultOpen || undefined}>
      <summary>{summary}</summary>
      {children}
    </details>
  )
}
