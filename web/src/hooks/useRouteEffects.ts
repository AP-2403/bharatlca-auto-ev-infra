// What should happen on every move between pages, in one place (App.tsx calls it once, inside the router):
//   - the new page starts at the top (unless the address names a heading: #section);
//   - the keyboard focus moves to the page (<main id="main" tabIndex={-1}>), so Tab continues from its start and
//     not from a link that is no longer on screen;
//   - the page's title is read out by screen readers (a polite live region).
// Only a change of path counts: a new ?query or #hash on the same page is the page's own business.
import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router-dom'

export const MAIN_ID = 'main'
const ANNOUNCER_ID = 'route-announcer'

function announcer(): HTMLElement {
  let el = document.getElementById(ANNOUNCER_ID)
  if (!el) {
    el = document.createElement('div')
    el.id = ANNOUNCER_ID
    el.className = 'sr-only'
    el.setAttribute('aria-live', 'polite')
    el.setAttribute('aria-atomic', 'true')
    document.body.append(el)
  }
  return el
}

export function useRouteEffects() {
  const { pathname, hash } = useLocation()
  const first = useRef(true)
  const hashRef = useRef(hash)
  useEffect(() => { hashRef.current = hash })
  useEffect(() => {
    // the first page of a visit starts where the browser put it, and takes no focus
    if (first.current) { first.current = false; return }
    const main = document.getElementById(MAIN_ID)
    if (!hashRef.current) {
      try { window.scrollTo(0, 0) } catch { /* no scrolling here (a test) */ }
      if (main && typeof main.scrollTo === 'function') main.scrollTo(0, 0)        // the database frame scrolls inside <main>
    }
    main?.focus({ preventScroll: true })
    // after the new page has set its title
    const t = setTimeout(() => { announcer().textContent = document.title }, 120)
    return () => clearTimeout(t)
  }, [pathname])
}
