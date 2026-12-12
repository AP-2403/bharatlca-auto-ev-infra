import type { MouseEvent } from 'react'
import { MAIN_ID } from '../hooks/useRouteEffects'

/** The first thing the keyboard reaches on every page: jumps past the top bar and side list to the page itself
 *  (<main id="main" tabIndex={-1}>). Hidden until it has the focus. */
export function SkipLink({ target = MAIN_ID, children = 'Skip to the page' }: { target?: string; children?: string }) {
  const go = (e: MouseEvent) => {
    const el = document.getElementById(target)
    if (!el) return
    e.preventDefault()
    el.focus()
    el.scrollIntoView?.({ block: 'start' })
  }
  return <a className="skip-link" href={`#${target}`} onClick={go}>{children}</a>
}
