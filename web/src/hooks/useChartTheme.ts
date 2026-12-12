// The colours a chart draws with, read once per theme change from the design tokens (styles/tokens.css) and handed
// to every chart in the Calculator and the Database. Charts follow the theme switch live: the hook renders again
// when the scheme on screen changes, so options built with useMemo(..., [theme]) are rebuilt. Data colours are the
// series slots (blue first), never the brand accent.
import { useMemo } from 'react'
import { useScheme, type Scheme } from '../theme'

export type ChartTheme = {
  scheme: Scheme
  text: string
  muted: string
  line: string
  grid: string
  surface: string
  bg: string
  accent: string
  danger: string
  /** categorical slots 1-4, fixed order: series[0] is slot 1 */
  series: [string, string, string, string]
  /** the gray of "everything else" */
  rest: string
  /** seven steps from few to many */
  ramp: string[]
  fontFamily: string
  monoFamily: string
  /** false when the person asked for less motion: pass it as ECharts `animation` */
  animation: boolean
  /** a ready tooltip style for ECharts */
  tooltip: { backgroundColor: string; borderColor: string; textStyle: { color: string } }
}

// used when a token cannot be read (a test without the stylesheet): the light values of tokens.css
const FALLBACK: Record<string, string> = {
  '--text': '#17201b', '--text-muted': '#5d6962', '--line': '#dfe4e0', '--chart-grid': '#e9ecea', '--surface': '#ffffff', '--bg': '#f6f7f5',
  '--accent': '#1f6f43', '--danger': '#a4262c',
  '--series-1': '#257de0', '--series-2': '#f47230', '--series-3': '#00b894', '--series-4': '#f2a600', '--chart-rest': '#c5cbc7',
  '--ramp-1': '#cce3fd', '--ramp-2': '#9dc8f7', '--ramp-3': '#6aabf1', '--ramp-4': '#338ced', '--ramp-5': '#2370cd', '--ramp-6': '#1757ac', '--ramp-7': '#0e3d7e',
  '--font-sans': 'system-ui, sans-serif', '--font-mono': 'ui-monospace, monospace',
}

/** Read the chart colours from the page as it is now (outside React: an export, a canvas helper). */
export function readChartTheme(scheme: Scheme, el: Element | null = typeof document === 'undefined' ? null : document.documentElement): ChartTheme {
  const css = el ? getComputedStyle(el) : null
  const v = (name: string) => css?.getPropertyValue(name).trim() || FALLBACK[name]
  const reduce = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    && !!window.matchMedia('(prefers-reduced-motion: reduce)')?.matches
  const surface = v('--surface'), line = v('--line'), text = v('--text')
  return {
    scheme, text, muted: v('--text-muted'), line, grid: v('--chart-grid'), surface, bg: v('--bg'), accent: v('--accent'), danger: v('--danger'),
    series: [v('--series-1'), v('--series-2'), v('--series-3'), v('--series-4')],
    rest: v('--chart-rest'),
    ramp: [1, 2, 3, 4, 5, 6, 7].map((i) => v(`--ramp-${i}`)),
    fontFamily: v('--font-sans'), monoFamily: v('--font-mono'),
    animation: !reduce,
    tooltip: { backgroundColor: surface, borderColor: line, textStyle: { color: text } },
  }
}

export function useChartTheme(): ChartTheme {
  const scheme = useScheme()
  return useMemo(() => readChartTheme(scheme), [scheme])
}
