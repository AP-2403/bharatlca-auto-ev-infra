// Helpers shared by the three parts of the Charts screen.
import { filteredPath } from '../../api/db'
import { exactFilter } from '../read'

/** A chart whose table is missing or unreadable is left out; the rest of the page still loads. */
export const opt = <T,>(p: Promise<T>): Promise<T | null> => p.catch(() => null)

/** A measured value; null (an average of nothing) is NaN, so it is left out rather than drawn as 0. */
export const num = (v: unknown): number => (typeof v === 'number' ? v : v === null || v === undefined || v === '' ? NaN : Number(v))

/** The filter that selects the records of one group key, or null when no exact filter can be written (exactFilter). */
export const eq = (column: string, key: unknown, category?: string) => exactFilter(column, key, category)

/** Address of a table narrowed to one group, or null when the group cannot be selected exactly. */
export const narrowed = (table: string, filters: (string | null)[], q?: string) =>
  (filters.every((f): f is string => f !== null) ? filteredPath(table, filters, q) : null)

