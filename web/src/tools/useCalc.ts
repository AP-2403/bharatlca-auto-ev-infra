// Loading a calculation: useLoad (cancel on change, latest answer wins) plus a Cancel the person can press while a
// slow Monte Carlo run is on its way, and a value that settles before it is sent (sliders).
import { useEffect, useState } from 'react'
import { useLoad, type Loaded } from '../hooks'

export type Calc<T> = Loaded<T> & {
  /** the person pressed Cancel for the current inputs: nothing is running and nothing is shown */
  cancelled: boolean
  cancel: () => void
  /** ask again after a Cancel */
  resume: () => void
}

/** `key` must change with every input of the request (useLoad). Cancel aborts the request in flight; changing any
 *  input afterwards starts a new one as usual. */
export function useCalc<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Calc<T> {
  const [stopped, setStopped] = useState<string | null>(null)
  const off = key !== null && stopped === key
  const q = useLoad(off ? null : key, load)
  return { ...q, cancelled: off, cancel: () => setStopped(key), resume: () => setStopped(null) }
}

/** `value` once it has stopped changing for `ms` (a slider being dragged sends one request, not twenty). */
export function useSettled<T>(value: T, ms = 400): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return settled
}
