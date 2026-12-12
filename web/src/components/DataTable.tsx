// The one table for figures and lists. It always has a caption (hidden from sight, read by screen readers) and
// column headers marked as such, scrolls sideways inside its own box on a narrow screen, and says so plainly when
// there is nothing to show. Text is left-aligned; numbers opt in to the right with `numeric`.
import type { ReactNode } from 'react'
import { cx } from './cx'
import { EmptyNote, Loading } from './Feedback'

export type Column<Row> = {
  key: string
  header: ReactNode
  /** right-aligned, tabular figures */
  numeric?: boolean
  nowrap?: boolean
  /** the cell; without it, row[key] is shown as text */
  render?: (row: Row, index: number) => ReactNode
  /** offer sorting on this column (the caller sorts: `sort` and `onSort`) */
  sortable?: boolean
  /** this column's cell is the row's header (<th scope="row">): usually the name column */
  rowHeader?: boolean
}

export type Sort = { key: string; dir: 'asc' | 'desc' }

export function DataTable<Row>({ columns, rows, caption, rowKey, empty, loading, sort, onSort, dense, sticky, monoHead, plain, className }: {
  columns: Column<Row>[]
  rows: Row[] | null | undefined
  /** what the table holds, for screen readers: "Stages of the life cycle and their share" */
  caption: string
  rowKey?: (row: Row, index: number) => string | number
  /** shown instead of rows when there are none: a sentence, or an <EmptyNote> */
  empty?: ReactNode
  loading?: boolean
  sort?: Sort | null
  onSort?: (next: Sort) => void
  dense?: boolean
  sticky?: boolean
  monoHead?: boolean
  /** no border and background of its own (a table inside a card) */
  plain?: boolean
  className?: string
}) {
  const none = !rows?.length
  const cell = (r: Row, c: Column<Row>, i: number): ReactNode => (c.render ? c.render(r, i) : String((r as Record<string, unknown>)[c.key] ?? '–'))
  return (
    <div className={cx('table-wrap', plain && 'table-wrap--plain', loading && rows?.length ? 'is-stale' : undefined, className)} tabIndex={none ? undefined : 0} role={none ? undefined : 'region'} aria-label={none ? undefined : caption}>
      <table className={cx('table', dense && 'table--dense', sticky && 'table--sticky', monoHead && 'table--mono-head')}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {columns.map((c) => {
              const on = sort?.key === c.key
              const cls = cx(c.numeric && 'num', c.nowrap && 'nw') || undefined
              if (!c.sortable || !onSort) return <th key={c.key} scope="col" className={cls}>{c.header}</th>
              return (
                <th key={c.key} scope="col" className={cls} aria-sort={on ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                  <button type="button" onClick={() => onSort({ key: c.key, dir: on && sort.dir === 'asc' ? 'desc' : 'asc' })}>{c.header}</button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {none ? (
            <tr><td colSpan={columns.length} className="table__empty">
              {loading ? <Loading inline /> : typeof empty === 'string' || empty === undefined ? <EmptyNote title={empty ?? 'Nothing to show yet'} /> : empty}
            </td></tr>
          ) : rows.map((r, i) => (
            <tr key={rowKey ? rowKey(r, i) : i}>
              {columns.map((c) => {
                const cls = cx(c.numeric && 'num', c.nowrap && 'nw') || undefined
                return c.rowHeader ? <th key={c.key} scope="row" className={cls}>{cell(r, c, i)}</th> : <td key={c.key} className={cls}>{cell(r, c, i)}</td>
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
