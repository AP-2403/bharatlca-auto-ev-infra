import { useRef, type KeyboardEvent, type ReactNode } from 'react'
import { cx } from './cx'

export type SegmentedOption<T extends string> = { value: T; label: string; icon?: ReactNode; disabled?: boolean }

/** Pick one of a few, all visible at once (a view switch, a small setting). A radio group: Tab reaches the chosen
 *  one, the arrow keys move and choose. `iconOnly` shows icons with the labels as names (the theme switch). */
export function Segmented<T extends string>({ value, options, onChange, label, size, iconOnly, className }: {
  value: T; options: SegmentedOption<T>[]; onChange: (v: T) => void; label: string; size?: 'sm'; iconOnly?: boolean; className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0
    if (!step) return
    const live = options.filter((o) => !o.disabled)
    const at = live.findIndex((o) => o.value === value)
    const next = live[(at + step + live.length) % live.length]
    if (!next) return
    e.preventDefault()
    onChange(next.value)
    box.current?.querySelector<HTMLButtonElement>(`[data-value="${CSS.escape(next.value)}"]`)?.focus()
  }
  return (
    <div ref={box} className={cx('seg', size === 'sm' && 'seg--sm', iconOnly && 'seg--icon', className)} role="radiogroup" aria-label={label} onKeyDown={onKey}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" data-value={o.value} aria-checked={o.value === value} disabled={o.disabled}
          tabIndex={o.value === value ? 0 : -1} aria-label={iconOnly ? o.label : undefined} title={iconOnly ? o.label : undefined}
          onClick={() => onChange(o.value)}>
          {o.icon}{!iconOnly && o.label}
        </button>
      ))}
    </div>
  )
}
