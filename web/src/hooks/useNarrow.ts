// Whether the screen is phone-width: the same 600px as the phone rules of the stylesheets (styles/tokens.css), and
// it follows the screen when it is turned or resized. False where there is no window (tests, the server).
import { useSyncExternalStore } from 'react'

const NARROW = '(max-width: 600px)'
const query = () => (typeof window !== 'undefined' && typeof window.matchMedia === 'function' ? window.matchMedia(NARROW) : null)

function watch(cb: () => void): () => void {
  const m = query()
  if (!m) return () => {}
  m.addEventListener('change', cb)
  return () => m.removeEventListener('change', cb)
}

/** True on a phone-width screen (600px and under), following changes of size. */
export function useNarrow(): boolean {
  return useSyncExternalStore(watch, () => !!query()?.matches, () => false)
}
