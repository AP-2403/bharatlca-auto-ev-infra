import { useCallback, useId, useRef, useState, type ReactNode } from 'react'
import { useDismiss } from '../hooks/useDismiss'
import { useFocusBack } from '../hooks/useFocusBack'
import { Badge } from './Badge'
import { Button } from './Button'
import type { ButtonSize, ButtonVariant } from './buttonClass'
import { cx } from './cx'

/** A button that opens a small panel under it (filters, a column picker, a menu). Closes on Escape, on a press
 *  outside, and when the content calls `close()`; the focus then returns to the button. */
export function Popover({ label, children, align = 'left', badge, variant, size, panelLabel, className }: {
  label: ReactNode
  children: (close: () => void) => ReactNode
  align?: 'left' | 'right'
  /** a count shown on the button ("Filters 2") */
  badge?: number
  variant?: ButtonVariant
  size?: ButtonSize
  /** names the panel for screen readers when the button's words are not enough */
  panelLabel?: string
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const btn = useRef<HTMLButtonElement>(null)
  const pid = useId()
  const close = useCallback(() => setOpen(false), [])
  useDismiss(open, box, close)
  useFocusBack(open, btn)
  return (
    <div className={cx('popover', className)} ref={box}>
      <Button ref={btn} variant={variant} size={size} aria-expanded={open} aria-controls={open ? pid : undefined} onClick={() => setOpen((o) => !o)}>
        {label}{badge ? <Badge tone="accent">{badge}</Badge> : null}<span aria-hidden="true" className="caret">▾</span>
      </Button>
      {open && <div id={pid} className={cx('popover__panel', align === 'right' && 'popover__panel--right')} role="group" aria-label={panelLabel}>{children(close)}</div>}
    </div>
  )
}
