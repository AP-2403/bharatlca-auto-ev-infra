// The browser tab's title, the same way on every page: "<Page> · BharatLCA". The landing page keeps its tagline
// (bare: true). useRouteEffects reads the title out after a move between pages.
import { useEffect } from 'react'

export const SITE_NAME = 'BharatLCA'

/** The full title for a page name. */
export function pageTitle(title: string, bare = false): string {
  return bare || !title ? title || SITE_NAME : `${title} · ${SITE_NAME}`
}

export function useTitle(title: string, opts: { bare?: boolean } = {}) {
  const full = pageTitle(title, opts.bare)
  useEffect(() => { document.title = full }, [full])
}
