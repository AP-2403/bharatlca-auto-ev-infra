// Pieces of ECharts options every Calculator chart shares, all coloured from the ChartTheme (hooks/useChartTheme.ts),
// so charts follow the theme switch and reduced motion, and no page writes a colour of its own.
import type { ChartTheme } from '../hooks'

/** Motion, font and tooltip look for any chart. */
export const base = (t: ChartTheme) => ({
  animation: t.animation,
  animationDuration: 250,
  textStyle: { fontFamily: t.fontFamily, color: t.text },
})

export const tooltip = (t: ChartTheme, trigger: 'item' | 'axis' = 'item') => ({ trigger, confine: true, ...t.tooltip })

/** A value axis: muted labels, soft grid lines. */
export const valueAxis = (t: ChartTheme, extra: Record<string, unknown> = {}) => ({
  type: 'value',
  axisLabel: { color: t.muted, hideOverlap: true }, // narrow plots drop clashing ticks
  splitLine: { lineStyle: { color: t.grid } },
  axisLine: { show: true, lineStyle: { color: t.line } },
  nameTextStyle: { color: t.muted },
  ...extra,
})

/** A category axis read top to bottom (stages, cases, parts). */
export const categoryAxis = (t: ChartTheme, names: string[], extra: Record<string, unknown> = {}) => ({
  type: 'category',
  inverse: true,
  data: names,
  axisTick: { show: false },
  axisLabel: { color: t.text },
  axisLine: { lineStyle: { color: t.line } },
  ...extra,
})

/** A muted span inside tooltip HTML. */
export const muted = (t: ChartTheme, html: string) => `<span style="color:${t.muted}">${html}</span>`

/** The series colour of a powertrain's fixed slot (1-4). */
export const slotColour = (t: ChartTheme, slot: number | undefined) => t.series[((slot ?? 1) - 1) % 4]

/** Room for category labels: a share of the screen, so long names wrap on a phone instead of squeezing the plot. */
export const labelWidth = (max = 240, share = 0.3) => Math.min(max, Math.round((typeof window === 'undefined' ? 1360 : window.innerWidth) * share))
