// The style rules the foundation promises, on the stylesheets as they are: three breakpoints, no old variable
// names, no var() nothing defines, colours only in tokens.css (for the files that have moved to the kit), and the
// two dark blocks saying the same thing. `npm run check:styles` (scripts/check-styles.mjs) applies the same rules
// to every file, source code included, and prints where each problem is.
import { describe, expect, it } from 'vitest'
import html from '../../index.html?raw'
import themeSource from '../theme.ts?raw'

const SHEETS = import.meta.glob<string>('../**/*.css', { query: '?raw', import: 'default', eager: true })
const CODE = import.meta.glob<string>(['../**/*.{ts,tsx}', '!../**/*.test.*', '!../api/schema.d.ts'], { query: '?raw', import: 'default', eager: true })
const noComments = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, '')
const sheets = Object.entries(SHEETS).map(([path, css]) => ({ file: path.replace(/^\.\//, 'src/styles/').replace(/^\.\.\//, 'src/'), css: noComments(css) }))
const tokens = sheets.find((s) => s.file === 'src/styles/tokens.css')!.css

/** Stylesheets that have moved to the shared tokens entirely: no colour literal may come back into these. The
 *  area files still to move (db.css, landing.css, login.css, settings.css, access.css) join as their builders finish. */
const COLOUR_FREE = ['src/styles/base.css', 'src/styles/components.css', 'src/auth/usermenu.css', 'src/viz.css', 'src/docs/docs.css', 'src/settings/settings.css', 'src/site/landing.css', 'src/auth/login.css']

const OLD_NAMES = ['--ink', '--ink-2', '--muted', '--dim', '--hover', '--panel', '--lift', '--lift-hover', '--mono', '--bad', '--bad-soft',
  '--saffron', '--saffron-2', '--surface-1', '--page', '--text-primary', '--text-secondary', '--grid', '--axis', '--border',
  '--status-warning', '--ramp', '--set-top']

/** Class names from before the kit (scripts/check-styles.mjs OLD_CLASSES says what each became). */
const OLD_CLASSES = ['muted', 'status', 'synthetic', 'db-btn', 'db-input', 'db-seg', 'db-sr', 'db-muted', 'db-hint', 'access-badge']

const hits = (re: RegExp, pick: (m: RegExpMatchArray) => string | null, files = sheets) =>
  files.flatMap((s) => [...s.css.matchAll(re)].map((m) => pick(m)).filter((x): x is string => x !== null).map((x) => `${s.file}: ${x}`))

describe('every stylesheet', () => {
  it('is found', () => {
    expect(sheets.length).toBeGreaterThan(8)
    expect(COLOUR_FREE.filter((f) => !sheets.some((s) => s.file === f))).toEqual([])
  })

  it('uses only the three breakpoints: 600, 860 and 1180px', () => {
    const bad = hits(/@(?:media|container)[^{]*\{/g, (m) => {
      const widths = [...m[0].matchAll(/(min-|max-)?(?:width|inline-size)\s*(?::|[<>]=?)\s*([\d.]+)(px|em|rem)/g)]
      const wrong = widths.filter((w) => !(w[3] === 'px' && (['600', '860', '1180'].includes(w[2]) || (w[1] === 'min-' && ['601', '861', '1181'].includes(w[2])))))
      return wrong.length ? m[0].trim() : null
    })
    expect(bad).toEqual([])
  })

  it('uses no variable name from before the shared tokens, and defines none (the alias block is gone)', () => {
    const bad = hits(/var\(\s*(--[\w-]+)|(?:^|[\s;{])(--[\w-]+)\s*:/g, (m) => (OLD_NAMES.includes(m[1] ?? m[2]) ? m[1] ?? m[2] : null))
    expect(bad).toEqual([])
    // nor does code read one (a chart reading getPropertyValue('--ink'), say)
    const inCode = Object.entries(CODE).flatMap(([f, code]) => [...code.matchAll(/['"`](--[\w-]+)['"`]/g)].filter((m) => OLD_NAMES.includes(m[1])).map((m) => `${f}: ${m[1]}`))
    expect(inCode).toEqual([])
  })

  it('uses no class name the kit replaced, in a selector or in a className', () => {
    const selectors = sheets.map((s) => ({ ...s, css: [...s.css.matchAll(/([^{}]+)\{/g)].map((m) => m[1]).filter((x) => !x.trim().startsWith('@')).join('\n') }))
    const re = new RegExp(`\\.(${OLD_CLASSES.join('|')})(?![\\w-])`, 'g')
    expect(hits(re, (m) => m[0], selectors)).toEqual([])
    const inCode = Object.entries(CODE).flatMap(([f, code]) => [...code.matchAll(/(?:className=\{?|cx\([^)]*?)(["'`])([^"'`]*)\1/g)]
      .flatMap((m) => m[2].split(/\s+/).filter((w) => OLD_CLASSES.includes(w)).map((w) => `${f}: ${w}`)))
    expect(inCode).toEqual([])
  })

  it('print.css hides and unwraps only classes that exist (the kit\'s, or ones the screens write)', () => {
    const print = sheets.find((s) => s.file === 'src/styles/print.css')!
    const kit = sheets.find((s) => s.file === 'src/styles/components.css')!.css + sheets.find((s) => s.file === 'src/styles/base.css')!.css
    const code = Object.values(CODE).join('\n')
    const named = new Set([...print.css.matchAll(/([^{}]+)\{/g)].flatMap((m) => [...m[1].matchAll(/\.([a-zA-Z][\w-]*)/g)].map((c) => c[1])))
    const gone = [...named].filter((c) => !new RegExp(`\\.${c}(?![\\w-])`).test(kit) && !new RegExp(`(^|[^\\w-])${c}([^\\w-]|$)`).test(code))
    expect(gone).toEqual([])
  })

  it('reads no variable that nothing defines', () => {
    const defined = new Set(sheets.flatMap((s) => [...s.css.matchAll(/(?:^|[\s;{])(--[\w-]+)\s*:/g)].map((m) => m[1])))
    // set from code (style={{ '--i': n }} or setProperty('--top-offset', ...)): any '--name' written as a string
    for (const code of Object.values(CODE)) for (const m of code.matchAll(/['"`](--[\w-]+)['"`]/g)) defined.add(m[1])
    const bad = hits(/var\(\s*(--[\w-]+)\s*(,)?/g, (m) => (defined.has(m[1]) || m[2] ? null : m[1]))
    expect([...new Set(bad)]).toEqual([])
  })

  it('keeps colour values out of the files that have moved to the tokens', () => {
    const moved = sheets.filter((s) => COLOUR_FREE.includes(s.file))
    const bad = hits(/#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])|\b(?:rgba?|hsla?)\(/g, (m) => m[0], moved.map((s) => ({
      ...s, css: s.css.replace(/[^{}]*\{/g, (sel) => sel.replace(/#/g, ' ')),          // "#main {" is a selector, not a colour
    })))
    expect(bad).toEqual([])
  })
})

describe('tokens', () => {
  const names = (block: string) => new Set([...block.matchAll(/(^|[\s;{])(--[\w-]+)\s*:/g)].map((m) => m[2]))
  const decls = (block: string) => new Map([...block.matchAll(/(?:^|[;\s{])((?:--)?[\w-]+)\s*:\s*([^;{}]+);/g)].map((m) => [m[1], m[2].replace(/\s+/g, ' ').trim()]))
  const light = tokens.slice(tokens.indexOf(':root {'), tokens.indexOf(':root[data-theme="dark"]'))
  const dark = tokens.slice(tokens.indexOf(':root[data-theme="dark"]'), tokens.indexOf('@media (prefers-color-scheme: dark)'))
  const device = tokens.slice(tokens.indexOf('@media (prefers-color-scheme: dark)'), tokens.indexOf('.skin-night {'))
  const night = tokens.slice(tokens.indexOf('.skin-night {'))

  it('defines every core colour in light, in dark and in the night skin', () => {
    const core = ['--bg', '--surface', '--surface-2', '--text', '--text-muted', '--line', '--accent', '--accent-ink', '--accent-soft', '--danger']
    for (const block of [light, dark, night]) expect(core.filter((n) => !names(block).has(n))).toEqual([])
    // what dark changes, light defines first
    expect([...names(dark)].filter((n) => !names(light).has(n))).toEqual([])
  })

  it('the dark theme is the same whether chosen or taken from the device', () => {
    const chosen = decls(dark), fromDevice = decls(device)
    expect(chosen.size).toBeGreaterThan(20)
    expect([...fromDevice]).toEqual([...chosen])
  })

  it('light text colours read at 4.5:1 or more where they are used as small text', () => {
    const v = decls(light)
    const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16))
    const lum = (h: string) => {
      const [r, g, b] = hex(h).map((c) => { const x = c / 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4 })
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    const ratio = (a: string, b: string) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05) }
    // color-mix(in srgb, var(--a) N%, var(--b)), as --warning-soft is written
    const colour = (name: string): string => {
      const val = v.get(name)!
      const m = val.match(/^color-mix\(in srgb, var\((--[\w-]+)\) (\d+)%, var\((--[\w-]+)\)\)$/)
      if (!m) return val.startsWith('var(') ? colour(val.slice(4, -1)) : val
      const [a, b, p] = [hex(colour(m[1])), hex(colour(m[3])), Number(m[2]) / 100]
      return `#${a.map((x, i) => Math.round(x * p + b[i] * (1 - p)).toString(16).padStart(2, '0')).join('')}`
    }
    const pairs: [string, string][] = [['--warning', '--warning-soft'], ['--warning', '--surface'], ['--sql-c', '--surface'],
      ['--danger', '--danger-soft'], ['--info', '--surface'], ['--text-muted', '--surface']]
    const low = pairs.map(([fg, bg]) => [fg, bg, ratio(colour(fg), colour(bg))] as const).filter(([, , r]) => r < 4.5)
    expect(low.map(([fg, bg, r]) => `${fg} on ${bg}: ${r.toFixed(2)}`)).toEqual([])
  })

  it('holds no rules for elements or classes other than the skins themselves', () => {
    const selectors = [...tokens.matchAll(/(^|})\s*([^{}@]+?)\s*\{/g)].map((m) => m[2].trim())
    expect(selectors.filter((s) => !/^(:root(\[data-theme="dark"\]|:not\(\[data-theme="light"\]\))?|\.skin-night)$/.test(s))).toEqual([])
  })
})

describe('the boot page', () => {
  it('applies the stored theme before the first paint, under the same key the app uses', () => {
    expect(html).toContain('bharatlca.theme')
    expect(themeSource).toContain("'bharatlca.theme'")
    expect(html.indexOf('bharatlca.theme')).toBeLessThan(html.indexOf('src="/src/main.tsx"'))
  })
  it('has a name, a description, an icon and a line to show while the app loads or when scripts are off', () => {
    expect(html).toMatch(/<title>BharatLCA<\/title>/)
    expect(html).toMatch(/<meta name="description"\s+content="[^"]{40,}"/)
    expect(html).toMatch(/<link rel="icon"[^>]+favicon-48\.png/)
    expect(html).toMatch(/<div class="boot" role="status">/)
    expect(html).toContain('<noscript>')
    expect(html).toMatch(/<html lang="en/)
  })
})
