// Loading a screen's code safely (A-DOCS-08, components/ErrorBoundary.tsx): retry a chunk that fails to load by
// reloading the page once, then hand the failure to the error boundary.
import { lazy, type ComponentType } from 'react'

/** Run `load`; on the first failure in this tab, reload the page (and never settle, so nothing renders in between).
 *  A second failure, or no sessionStorage, is passed on to the error boundary. */
export function loadOnce<M>(load: () => Promise<M>, flag: string, reload: () => void = () => window.location.reload()): Promise<M> {
  return load().then(
    (m) => {
      try { sessionStorage.removeItem(flag) } catch { /* storage blocked: nothing to clear */ }
      return m
    },
    (err: unknown) => {
      let first = false
      try {
        first = sessionStorage.getItem(flag) !== '1'
        if (first) sessionStorage.setItem(flag, '1')
      } catch { first = false }                                   // cannot remember a reload: do not risk a loop
      if (!first) throw err
      reload()
      return new Promise<M>(() => {})
    },
  )
}

/** A screen in its own chunk, downloaded on first visit: `const DbQuery = lazyPage('db-query', () => import('./db/DbQuery'))`.
 *  `name` only keys the reload-once mark. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function lazyPage<T extends ComponentType<any>>(name: string, load: () => Promise<{ default: T }>) {
  return lazy(() => loadOnce(load, `bharatlca-${name}-reload`))
}
