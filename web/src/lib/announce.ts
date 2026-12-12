// One polite live region for good news ("Saved.", "Ravi is now Read & write."), always in the page. A status box that
// appears together with its text is often not read by NVDA or JAWS: a region must already exist when its text
// changes. components/Feedback.tsx (Msg) writes its result line here; the route announcer (hooks/useRouteEffects.ts)
// is a separate region, so a page title and a result never cut each other off.
const ID = 'status-announcer'
let pending: ReturnType<typeof setTimeout> | undefined

function region(): HTMLElement {
  let el = document.getElementById(ID)
  if (!el) {
    el = document.createElement('div')
    el.id = ID
    el.className = 'sr-only'
    el.setAttribute('aria-live', 'polite')
    el.setAttribute('aria-atomic', 'true')
    document.body.append(el)
  }
  return el
}

/** Read `text` out politely. Emptied first and written a moment later, so the same sentence twice is read twice
 *  and a region made just now is in place before its text arrives. */
export function announce(text: string): void {
  if (typeof document === 'undefined') return
  const el = region()
  el.textContent = ''
  clearTimeout(pending)
  pending = setTimeout(() => { el.textContent = text }, 100)
}
