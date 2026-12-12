import type { ReactNode } from 'react'
import { useChartTheme, type ChartTheme } from '../hooks/useChartTheme'
import { Disclosure } from './Card'
import { cx } from './cx'

/** The frame every chart sits in. It hands the chart the current colours (so it follows the theme switch live and
 *  respects reduced motion), describes the picture in words for people who cannot see it (`summary`), and always
 *  offers the same figures as a table (`table`).
 *
 *    <ChartFrame summary="Life-cycle emissions by stage; materials are the largest" table={<DataTable ... />}>
 *      {(theme) => <ReactECharts option={build(theme)} style={{ height: 320 }} />}
 *    </ChartFrame>
 */
export function ChartFrame({ summary, table, tableLabel = 'Show as a table', tableOpen, tableClassName, note, height, className, children }: {
  /** one sentence saying what the chart shows and its main point */
  summary: string
  /** the same figures as a table (a <DataTable>) */
  table?: ReactNode
  tableLabel?: string
  /** start with the table open */
  tableOpen?: boolean
  /** a class for the table's fold (a surface's own layout) */
  tableClassName?: string
  /** a quiet line under the chart, before the table (what it leaves out, say) */
  note?: ReactNode
  /** reserve the chart's height so the page does not jump while it loads */
  height?: number
  className?: string
  children: ReactNode | ((theme: ChartTheme) => ReactNode)
}) {
  const theme = useChartTheme()
  return (
    <figure className={cx('chart-frame', className)}>
      <div className="chart-frame__plot" role="img" aria-label={summary} style={height ? { minHeight: height } : undefined}>
        {typeof children === 'function' ? children(theme) : children}
      </div>
      {note && <p className="hint chart-frame__note">{note}</p>}
      {table && <Disclosure summary={tableLabel} defaultOpen={tableOpen} className={tableClassName}>{table}</Disclosure>}
    </figure>
  )
}
