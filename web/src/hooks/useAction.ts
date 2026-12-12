// Run one action at a time (save, delete, send): busy while it runs, then a short "ok" line that fades, or the
// problem in one plain sentence (lib/errors.ts). Pair it with <Msg ok={ok} bad={bad} /> next to the button.
import { useCallback, useEffect, useRef, useState } from 'react'
import { isAbort, problem } from '../lib/errors'

/** How long good news stays on screen. */
export const OK_MS = 6000

export function useAction() {
  const [busy, setBusy] = useState<string | null>(null)
  const [ok, setOk] = useState<string | null>(null)
  const [bad, setBad] = useState<string | null>(null)
  const live = useRef(true)
  useEffect(() => { live.current = true; return () => { live.current = false } }, [])
  useEffect(() => {
    if (!ok) return
    const t = setTimeout(() => { if (live.current) setOk(null) }, OK_MS)
    return () => clearTimeout(t)
  }, [ok])
  /** `name` says which button is busy; `done` is the good news ("Saved."), or a function of the result. */
  const run = useCallback(async <T,>(name: string, fn: () => Promise<T>, done?: string | ((r: T) => string | null)): Promise<T | undefined> => {
    setBusy(name); setOk(null); setBad(null)
    try {
      const r = await fn()
      if (live.current && done) setOk(typeof done === 'string' ? done : done(r))
      return r
    } catch (e) {
      if (live.current && !isAbort(e)) setBad(problem(e))
      return undefined
    } finally {
      if (live.current) setBusy(null)
    }
  }, [])
  const clear = useCallback(() => { setOk(null); setBad(null) }, [])
  return { busy, ok, bad, run, clear }
}
