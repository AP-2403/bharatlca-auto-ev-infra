// The site banner an admin set (GET /site/banner, public), read once per page load and shared by every top bar.
// The settings page asks for a fresh copy after an admin changes it.
import { useEffect, useState } from 'react'
import { site, type Banner } from '../api/account'

let cached: Promise<Banner | null> | null = null
const listeners = new Set<(b: Banner | null) => void>()

function load(): Promise<Banner | null> {
  cached ??= site.banner().catch(() => null)          // no banner when the API cannot say
  return cached
}

/** Read the banner again and show the new one everywhere. */
export function refreshBanner(): void {
  cached = null
  void load().then((b) => { for (const fn of listeners) fn(b) })
}

export function useBanner(): Banner | null {
  const [b, setB] = useState<Banner | null>(null)
  useEffect(() => {
    let live = true
    void load().then((x) => { if (live) setB(x) })
    listeners.add(setB)
    return () => { live = false; listeners.delete(setB) }
  }, [])
  return b
}
