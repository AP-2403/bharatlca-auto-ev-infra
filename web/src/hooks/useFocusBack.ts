import { useEffect, useRef, type RefObject } from 'react'

/** Puts the keyboard focus on `ref` when `open` turns from true to false: a box that held the focus has closed. */
export function useFocusBack(open: boolean, ref: RefObject<HTMLElement | null>) {
  const was = useRef(open)
  useEffect(() => {
    if (was.current && !open) ref.current?.focus()
    was.current = open
  }, [open, ref])
}
