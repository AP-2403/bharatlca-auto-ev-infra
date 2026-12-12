// Runs before every test file (vitest.config.ts). Screens rendered in a jsdom test are unmounted after each test,
// and whatever a test left in the page or in localStorage is cleared, so tests do not leak into each other.
import { afterEach } from 'vitest'

afterEach(async () => {
  if (typeof document === 'undefined') return // plain Node test: nothing was rendered
  const { cleanup } = await import('@testing-library/react')
  cleanup()
  document.documentElement.removeAttribute('data-theme')
  try { localStorage.clear() } catch { /* a test replaced localStorage with a stand-in */ }
})
