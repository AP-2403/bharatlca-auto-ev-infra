// Where the schema diagram's dragged boxes are kept (localStorage), one set per level of detail: a box is taller
// with all its columns, so a place chosen at one level would overlap its neighbours at another.

export type Detail = 'keys' | 'all' | 'none'
export type Pt = { x: number; y: number }

/** The bare key holds positions saved before they were kept per level (see readMoved). */
export const POS_KEY = 'bharatlca.db.schema.positions'
export const posKey = (d: Detail) => `${POS_KEY}.${d}`

/** Boxes moved at `detail`, by table name. */
export function readMoved(detail: Detail): Record<string, Pt> {
  try {
    // positions saved before they were kept per level were made at the level the page opens with, Keys (the level
    // itself was never saved): they move there once, and the other levels start from the automatic layout
    const old = localStorage.getItem(POS_KEY)
    if (old !== null) {
      if (localStorage.getItem(posKey('keys')) === null) localStorage.setItem(posKey('keys'), old)
      localStorage.removeItem(POS_KEY)
    }
    const v = JSON.parse(localStorage.getItem(posKey(detail)) ?? '{}') as Record<string, Pt>
    return v && typeof v === 'object' && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).filter(([, p]) => p && Number.isFinite(p.x) && Number.isFinite(p.y))) : {}
  } catch { return {} }
}

export function savePositions(detail: Detail, moved: Record<string, Pt>) {
  try {
    if (Object.keys(moved).length) localStorage.setItem(posKey(detail), JSON.stringify(moved))
    else localStorage.removeItem(posKey(detail))
  } catch { /* the layout is then only kept for this visit */ }
}
