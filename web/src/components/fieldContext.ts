import { createContext, useContext } from 'react'

/** What a <Field> tells the control inside it: its id (the label points at it), the ids of its help and error
 *  lines (aria-describedby), and whether it is in error. */
export type FieldWiring = { id: string; describedBy?: string; invalid?: boolean }
export const FieldContext = createContext<FieldWiring | null>(null)
export const useField = () => useContext(FieldContext)

/** The id of a field's help line: `<input id={x} aria-describedby={helpId(x)} />` when wiring by hand. */
export const helpId = (id: string) => `${id}-help`
export const errorId = (id: string) => `${id}-error`
