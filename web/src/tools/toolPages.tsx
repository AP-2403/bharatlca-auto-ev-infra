// The Calculator's pages: one list for the routes (App.tsx) and for the side list (ToolsLayout.tsx), so the two
// cannot disagree. Each page is its own chunk, downloaded on first visit (lib/loadOnce.ts).
// needs: 'editor' = read & write access or more; 'admin' = admins only (A-AUTH-08; the API enforces the same).
import type { ComponentType, LazyExoticComponent } from 'react'
import { lazyPage } from '../lib/loadOnce'

export type ToolPage = {
  /** the address, under /tools */
  path: string
  /** the name in the side list and the menu */
  label: string
  group: 'Calculator' | 'More'
  needs?: 'editor' | 'admin'
  Page: LazyExoticComponent<ComponentType>
}

export const TOOL_PAGES: readonly ToolPage[] = [
  { path: '/tools', label: 'Assess', group: 'Calculator', Page: lazyPage('tools-assess', () => import('../pages/Assess')) },
  { path: '/tools/compare', label: 'Compare', group: 'Calculator', Page: lazyPage('tools-compare', () => import('../pages/Compare')) },
  { path: '/tools/battery', label: 'Battery', group: 'Calculator', Page: lazyPage('tools-battery', () => import('../pages/Battery')) },
  { path: '/tools/scenarios', label: 'Scenarios', group: 'Calculator', Page: lazyPage('tools-scenarios', () => import('../pages/Scenarios')) },
  { path: '/tools/map', label: 'State map', group: 'Calculator', Page: lazyPage('tools-map', () => import('../pages/StateMap')) },
  { path: '/tools/quality', label: 'Data quality', group: 'Calculator', Page: lazyPage('tools-quality', () => import('../pages/Quality')) },
  { path: '/tools/contribute', label: 'Add data (templates)', group: 'More', needs: 'editor', Page: lazyPage('tools-contribute', () => import('../pages/Contribute')) },
  { path: '/tools/provenance', label: 'Provenance', group: 'More', Page: lazyPage('tools-provenance', () => import('../pages/Provenance')) },
  { path: '/tools/review', label: 'Review queue', group: 'More', needs: 'admin', Page: lazyPage('tools-review', () => import('../pages/Review')) },
  { path: '/tools/about', label: 'About', group: 'More', Page: lazyPage('tools-about', () => import('../pages/About')) },
]

/** Addresses from before the calculator moved under /tools: /compare -> /tools/compare. */
export const OLD_TOOL_PATHS = TOOL_PAGES.filter((p) => p.path !== '/tools').map((p) => p.path.slice('/tools/'.length))
