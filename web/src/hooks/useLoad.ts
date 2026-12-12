// The one way a screen loads data. `load` runs when `key` changes (and on reload()); it is handed an AbortSignal
// that fires when the person moves on, so a slow earlier answer is cancelled and can never overwrite a later one.
// While the next answer is on its way the last one stays on screen (no flicker); a failure is kept as `error`,
// never turned into an empty list.
import { useCallback, useEffect, useRef, useState } from 'react'
import { isAbort } from '../lib/errors'

export type Loaded<T> = {
  data: T | null
  error: Error | null
  /** a request for the current key is running */
  loading: boolean
  /** `data` belongs to an earlier key (shown while the new one loads) */
  stale: boolean
  /** ask again with the same key (a "Try again" button) */
  reload: () => void
}

type Done<T> = { id: string; key: string; data: T | null; error: Error | null }

/** `key: null` means "nothing to load yet": no request is made and `data` is null. */
export function useLoad<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Loaded<T> {
  const [tick, setTick] = useState(0)
  const [done, setDone] = useState<Done<T> | null>(null)
  const fn = useRef(load)
  useEffect(() => { fn.current = load })
  const id = key === null ? null : `${tick}\u0000${key}`
  useEffect(() => {
    if (id === null || key === null) return
    const ctl = new AbortController()
    let live = true
    fn.current(ctl.signal).then(
      (data) => { if (live) setDone({ id, key, data, error: null }) },
      (e: unknown) => { if (live && !isAbort(e)) setDone({ id, key, data: null, error: e instanceof Error ? e : new Error(String(e)) }) },
    )
    return () => { live = false; ctl.abort() }
  }, [id, key])
  const reload = useCallback(() => setTick((t) => t + 1), [])
  if (key === null) return { data: null, error: null, loading: false, stale: false, reload }
  const loading = done?.id !== id
  return {
    data: done?.data ?? null,
    error: loading ? null : done?.error ?? null,
    loading,
    stale: loading && !!done && done.key !== key && done.data !== null,
    reload,
  }
}
