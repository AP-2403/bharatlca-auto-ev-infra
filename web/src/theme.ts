// Light, dark, or follow the device. Applied as data-theme on <html>, which styles/tokens.css keys its dark values
// on. The choice is kept in this browser, and index.html applies it before the first paint (the same key and rule as
// here: keep the two in step). For a signed-in account it is also kept on the server with the other personal
// settings (/me/prefs): AuthContext registers a saver for that, and applies the account's saved theme when the
// account loads. Guests keep it in the browser only. A choice made in another tab of this browser arrives through
// the storage event. The landing and sign-in pages are always dark (.skin-night) and show no switch.
import { useEffect, useState, useSyncExternalStore } from 'react'

export type ThemeChoice = 'light' | 'dark' | 'system'
export type Scheme = 'light' | 'dark'
const KEY = 'bharatlca.theme'
/** The browser chrome colour for each scheme (tokens.css --bg); index.html carries the same two values. */
const CHROME: Record<Scheme, string> = { light: '#f6f7f5', dark: '#0e1210' }

function stored(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : 'system'
  } catch { return 'system' }
}

const deviceDark = () => typeof window !== 'undefined' && typeof window.matchMedia === 'function'
  && !!window.matchMedia('(prefers-color-scheme: dark)')?.matches

/** The scheme on screen right now: the chosen one, or the device's when "same as this device". */
export function resolvedScheme(): Scheme {
  const t = typeof document === 'undefined' ? null : document.documentElement.getAttribute('data-theme')
  return t === 'light' || t === 'dark' ? t : deviceDark() ? 'dark' : 'light'
}

export function applyTheme(choice: ThemeChoice) {
  const root = document.documentElement
  if (choice === 'system') root.removeAttribute('data-theme')
  else root.setAttribute('data-theme', choice)
  // the phone's browser bar follows a chosen theme; with "same as this device" the two media-keyed tags decide
  const scheme = resolvedScheme()
  document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]').forEach((m) => {
    const own = m.dataset.scheme as Scheme | undefined
    if (own) m.content = choice === 'system' ? CHROME[own] : CHROME[scheme]
  })
  for (const fn of schemeListeners) fn()
}

function remember(choice: ThemeChoice) {
  try { if (choice === 'system') localStorage.removeItem(KEY); else localStorage.setItem(KEY, choice) } catch { /* kept for this visit only */ }
}

// every theme switch on screen (top bar, settings page) shows the same choice
const listeners = new Set<(c: ThemeChoice) => void>()
// charts and anything else that reads colours from the page redraw when the scheme on screen changes
const schemeListeners = new Set<() => void>()
let saver: ((c: ThemeChoice) => void) | null = null
let wired = false

/** Apply the stored choice (called from main.tsx; index.html has already done it before the first paint), and
 *  follow a choice made in another tab and the device's own switch between light and dark. */
export function initTheme() {
  applyTheme(stored())
  if (wired || typeof window === 'undefined') return
  wired = true
  window.addEventListener('storage', (e) => {
    if (e.key !== null && e.key !== KEY) return
    const c = stored()
    applyTheme(c)
    for (const fn of listeners) fn(c)
  })
  const mq = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null
  mq?.addEventListener?.('change', () => { for (const fn of schemeListeners) fn() })
}

/** Where a choice made on screen is also saved (the account's prefs). Returns a function that removes it. */
export function setThemeSaver(fn: ((c: ThemeChoice) => void) | null): () => void {
  saver = fn
  return () => { if (saver === fn) saver = null }
}

/** Apply, remember and announce a choice. `save: false` for a choice that came from the server itself. */
export function setTheme(choice: ThemeChoice, opts: { save?: boolean } = {}) {
  applyTheme(choice)
  remember(choice)
  for (const fn of listeners) fn(choice)
  if (opts.save !== false) saver?.(choice)
}

export function useTheme(): [ThemeChoice, (c: ThemeChoice) => void] {
  const [choice, setChoice] = useState<ThemeChoice>(stored)
  useEffect(() => {
    listeners.add(setChoice)
    return () => { listeners.delete(setChoice) }
  }, [])
  // the choice in force on arrival is applied (it may have been stored by another tab)
  useEffect(() => { applyTheme(choice) }, [choice])
  return [choice, (c: ThemeChoice) => { setChoice(c); setTheme(c) }]
}

function subscribeScheme(fn: () => void): () => void {
  schemeListeners.add(fn)
  // a data-theme change made outside setTheme (a test, the boot script) and the device's own switch count too
  const watch = typeof MutationObserver === 'undefined' ? null : new MutationObserver(fn)
  watch?.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  const mq = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null
  mq?.addEventListener?.('change', fn)
  return () => { schemeListeners.delete(fn); watch?.disconnect(); mq?.removeEventListener?.('change', fn) }
}

/** 'light' or 'dark' as shown right now; the component renders again when the switch, another tab or the device
 *  changes it. */
export function useScheme(): Scheme {
  return useSyncExternalStore(subscribeScheme, resolvedScheme, () => 'light')
}
