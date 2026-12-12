// Retry a lazily loaded chunk by reloading the page once (A-DOCS-08, LoadBoundary.tsx).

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
