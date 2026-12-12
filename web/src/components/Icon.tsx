import type { ReactNode } from 'react'

/** One outline icon from components/icons.ts. Decorative: the control it sits in carries the words. */
export function Icon({ d, size = 18, width = 1.7 }: { d: string; size?: number; width?: number }): ReactNode {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" focusable="false">
      <path d={d} fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
