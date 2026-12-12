// Runs before every test file (vitest.config.ts). Screens rendered in a jsdom test are unmounted after each test,
// and whatever a test left in the page or in localStorage is cleared, so tests do not leak into each other.
import { afterEach } from 'vitest'

// jsdom has no scrolling and prints "Not implemented" for every call: the app scrolls to the top on each move
// between pages (hooks/useRouteEffects.ts), so give it a quiet stand-in
if (typeof window !== 'undefined') window.scrollTo = (() => {}) as typeof window.scrollTo

// The page's polite region (lib/announce.ts) repeats each "Saved." for screen readers a moment later. Queries by
// text look at what is shown, so they skip it, or a findByText would find the sentence twice depending on timing.
// findBy and waitFor wait up to 4 s (the default is 1 s): on a busy machine a mocked answer can take longer than a
// second to reach the screen, and a wait that passes returns at once, so this costs nothing when things are quick.
if (typeof document !== 'undefined') {
  const { configure } = await import('@testing-library/react')
  configure({ defaultIgnore: 'script, style, #status-announcer', asyncUtilTimeout: 4000 })
}

afterEach(async () => {
  if (typeof document === 'undefined') return // plain Node test: nothing was rendered
  const { cleanup } = await import('@testing-library/react')
  cleanup()
  document.documentElement.removeAttribute('data-theme')
  try { localStorage.clear() } catch { /* a test replaced localStorage with a stand-in */ }
})
