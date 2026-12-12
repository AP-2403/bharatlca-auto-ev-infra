#!/usr/bin/env node
// Style rules of the web app, checked by machine (npm run check:styles). It fails (exit 1) when it finds:
//   1. a colour literal (#hex, rgb(), rgba(), hsl(), hsla(), or a name such as white) outside src/styles/tokens.css
//   2. a width breakpoint other than 600 / 860 / 1180 px (the three in tokens.css; 601 / 861 / 1181 as min-width)
//   3. an old variable name (--ink, --muted, --saffron ...) that was renamed to a shared token
//   4. var(--name) for a name nothing defines (a typo, or a token that was removed)
//   5. the two dark blocks of tokens.css no longer saying the same thing
//   6. an old class name (.muted, .status, .db-btn ...) that the kit replaced, in a selector or a className
//
//   node scripts/check-styles.mjs                 every stylesheet and source file under src/
//   node scripts/check-styles.mjs src/db src/pages    only files under these paths (rule 5 runs when tokens.css is in scope)
//   node scripts/check-styles.mjs --summary       one line per file
//
// ALLOWED, and why (keep this list short; each entry is a place a literal cannot be a token):
//   src/styles/tokens.css        the home of every colour value
//   src/styles/print.css         paper is black on white whatever the theme: it re-declares token VALUES for print
//   index.html                   the boot line shows before any stylesheet has loaded (not scanned at all)
//   src/theme.ts                 CHROME: the browser's own toolbar colour (<meta name="theme-color">) cannot read CSS
//   src/hooks/useChartTheme.ts   FALLBACK: chart colours where no stylesheet is applied (tests)
//   a line ending in  check-styles: allow <reason>  inside a comment
// Test files (*.test.ts, *.test.tsx, src/test/) and the generated src/api/schema.d.ts are not scanned.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const WEB = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const SRC = join(WEB, 'src')
const TOKENS = 'src/styles/tokens.css'
const BREAKPOINTS = new Set([600, 860, 1180])
const MIN_BREAKPOINTS = new Set([601, 861, 1181])

/** Files where a colour literal is right, whole file or only what matches `only`. */
const COLOUR_OK = [
  { file: TOKENS },
  { file: 'src/styles/print.css' },
  { file: 'src/theme.ts', only: /CHROME/ },
  { file: 'src/hooks/useChartTheme.ts' },
]

/** Names from before the shared tokens, and what each became. */
const OLD_NAMES = {
  '--ink': '--text (app) or --bg (night skin)', '--ink-2': '--surface-2', '--muted': '--text-muted', '--dim': '--text-muted',
  '--hover': '--surface-2', '--panel': '--surface', '--lift': '--shadow-1', '--lift-hover': '--shadow-2', '--mono': '--font-mono',
  '--bad': '--danger', '--bad-soft': '--danger-soft', '--saffron': '--accent', '--saffron-2': '--accent-2',
  '--surface-1': '--surface', '--page': '--bg', '--text-primary': '--text', '--text-secondary': '--text-muted',
  '--grid': '--chart-grid', '--axis': '--line', '--border': '--line', '--status-warning': '--warning',
  '--ramp': '--ramp-1 ... --ramp-7', '--set-top': '--top-offset',
}
/** Class names from before the kit, and what each became. None may come back, as a selector or in a className. */
const OLD_CLASSES = {
  muted: '.text-muted', status: 'Msg or .app-side__foot', synthetic: 'Badge tone="warning"', 'db-btn': 'Button (.btn)',
  'db-input': 'Input (.input)', 'db-seg': 'Segmented (.seg)', 'db-sr': '.sr-only', 'db-muted': '.text-muted', 'db-hint': 'Field hint (.hint)',
  'access-badge': 'Badge or RoleBadge',
}
const OLD_CLASS_RE = new RegExp(`\\.(${Object.keys(OLD_CLASSES).join('|')})(?![\\w-])`, 'g')

const HEX = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![0-9a-zA-Z_-])/g
const FUNC = /\b(?:rgba?|hsla?)\(/g
/** Named colours people reach for (stylesheets only; "transparent" and "currentColor" are fine). */
const NAMED = /(?<![\w-])(?:white|black|red|green|blue|gray|grey|orange|yellow|purple|silver)(?![\w-])/g
const ALLOW_LINE = /check-styles:\s*allow\b/

// ---------------------------------------------------------------- files
function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) { if (name !== 'node_modules') walk(p, out) } else out.push(p)
  }
  return out
}
const rel = (p) => relative(WEB, p).split(sep).join('/')
const isTest = (f) => /\.test\.tsx?$/.test(f) || f.startsWith('src/test/')
const all = walk(SRC).map(rel).filter((f) => !isTest(f) && f !== 'src/api/schema.d.ts').sort()
const cssFiles = all.filter((f) => f.endsWith('.css'))
const codeFiles = all.filter((f) => /\.tsx?$/.test(f))

const args = process.argv.slice(2)
const summary = args.includes('--summary')
const scopes = args.filter((a) => !a.startsWith('--')).map((a) => rel(resolve(process.cwd(), a)).replace(/\/$/, ''))
const inScope = (f) => scopes.length === 0 || scopes.some((s) => f === s || f.startsWith(s + '/'))

const read = (f) => readFileSync(join(WEB, f), 'utf8')
const lineOf = (text, at) => text.slice(0, at).split('\n').length
/** The same text with comments blanked out (same length, same line breaks), so positions still point at the file. */
const blank = (text, re) => text.replace(re, (m) => m.replace(/[^\n]/g, ' '))
const noCssComments = (text) => blank(text, /\/\*[\s\S]*?\*\//g)
const noCodeComments = (text) => blank(blank(text, /\/\*[\s\S]*?\*\//g), /(^|[\s;{}(),])\/\/[^\n]*/g)

const found = [] // { file, line, rule, text }
const add = (file, line, rule, text) => { if (inScope(file)) found.push({ file, line, rule, text }) }
const allowedLines = (text) => new Set(text.split('\n').flatMap((l, i) => (ALLOW_LINE.test(l) ? [i + 1] : [])))
const colourOk = (file, lineText) => COLOUR_OK.some((a) => a.file === file && (!a.only || a.only.test(lineText)))

// ---------------------------------------------------------------- what is defined
const defined = new Set()
for (const f of cssFiles) for (const m of noCssComments(read(f)).matchAll(/(^|[\s;{])(--[\w-]+)\s*:/g)) defined.add(m[2])
// set from code (element.style.setProperty('--x', ...) or style={{ '--x': ... }})
for (const f of codeFiles) for (const m of read(f).matchAll(/['"`](--[\w-]+)['"`]/g)) defined.add(m[1])

// ---------------------------------------------------------------- stylesheets
/** Walk a stylesheet as preludes (text before "{") and declarations (text before ";" or "}"). */
function pieces(text) {
  const out = []
  let start = 0, quote = null, paren = 0
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (quote) { if (c === '\\') i++; else if (c === quote) quote = null; continue }
    if (c === '"' || c === "'") { quote = c; continue }
    if (c === '(') paren++
    else if (c === ')') paren = Math.max(0, paren - 1)
    else if (paren === 0 && (c === '{' || c === '}' || c === ';')) {
      const body = text.slice(start, i)
      if (body.trim()) out.push({ kind: c === '{' ? 'prelude' : 'decl', at: start + (body.length - body.trimStart().length), text: body.trim() })
      start = i + 1
    }
  }
  return out
}

for (const file of cssFiles) {
  const raw = read(file)
  const text = noCssComments(raw)
  const rawLines = raw.split('\n')
  const ok = allowedLines(raw)
  for (const p of pieces(text)) {
    const line = lineOf(text, p.at)
    if (p.kind === 'prelude') {
      if (!/^@/.test(p.text)) for (const m of p.text.matchAll(OLD_CLASS_RE)) if (!ok.has(lineOf(text, p.at + m.index))) add(file, lineOf(text, p.at + m.index), 'old-class', `.${m[1]} is now ${OLD_CLASSES[m[1]]}`)
      if (!/^@(media|container)\b/.test(p.text)) continue
      for (const m of p.text.matchAll(/\(\s*(min-|max-)?(?:width|inline-size)\s*(?::|[<>]=?)\s*([\d.]+)(px|em|rem)\s*\)|([\d.]+)(px|em|rem)\s*[<>]=?\s*(?:width|inline-size)/g)) {
        const n = Number(m[2] ?? m[4]), unit = m[3] ?? m[5]
        const good = unit === 'px' && (BREAKPOINTS.has(n) || (m[1] === 'min-' && MIN_BREAKPOINTS.has(n)))
        if (!good && !ok.has(line)) add(file, line, 'breakpoint', `${p.text}  (only 600, 860 and 1180px exist)`)
      }
      continue
    }
    // a declaration, possibly over several lines: report each offending line once
    const offs = []
    for (const m of p.text.matchAll(HEX)) offs.push([m.index, m[0], 'colour'])
    for (const m of p.text.matchAll(FUNC)) offs.push([m.index, m[0] + '…)', 'colour'])
    const colon = p.text.indexOf(':')
    if (colon > 0) for (const m of p.text.slice(colon).matchAll(NAMED)) offs.push([colon + m.index, m[0], 'colour'])
    for (const m of p.text.matchAll(/var\(\s*(--[\w-]+)\s*(,)?/g)) {
      if (OLD_NAMES[m[1]]) offs.push([m.index, `${m[1]} is now ${OLD_NAMES[m[1]]}`, 'old-name'])
      else if (!defined.has(m[1]) && !m[2]) offs.push([m.index, `${m[1]} is not defined anywhere`, 'unknown-variable'])
    }
    const def = /^(--[\w-]+)\s*:/.exec(p.text)
    if (def && OLD_NAMES[def[1]]) offs.push([0, `${def[1]} is now ${OLD_NAMES[def[1]]}`, 'old-name'])
    for (const [i, what, rule] of offs) {
      const l = lineOf(text, p.at + i)
      if (ok.has(l)) continue
      if (rule === 'colour' && colourOk(file, rawLines[l - 1] ?? '')) continue
      add(file, l, rule, what)
    }
  }
}

// ---------------------------------------------------------------- code
for (const file of codeFiles) {
  const raw = read(file)
  const text = noCodeComments(raw)
  const ok = allowedLines(raw)
  text.split('\n').forEach((lineText, i) => {
    const line = i + 1
    if (ok.has(line)) return
    if (!colourOk(file, lineText)) {
      // a hex colour is always written inside a string in code; "#" elsewhere is a private field or a link target
      for (const m of lineText.matchAll(HEX)) if (/['"`,\s=]/.test(lineText[m.index - 1] ?? ' ') && /['"`]/.test(lineText)) add(file, line, 'colour', m[0])
      for (const m of lineText.matchAll(FUNC)) add(file, line, 'colour', m[0] + '…)')
    }
    for (const m of lineText.matchAll(/(?:var\(\s*|['"`])(--[\w-]+)/g)) if (OLD_NAMES[m[1]]) add(file, line, 'old-name', `${m[1]} is now ${OLD_NAMES[m[1]]}`)
    // class names: what className="..." / className={`...`} / cx('...') write
    for (const m of lineText.matchAll(/(?:className=\{?|cx\([^)]*?)(["'`])([^"'`]*)\1/g)) {
      for (const word of m[2].split(/\s+/)) if (Object.hasOwn(OLD_CLASSES, word)) add(file, line, 'old-class', `${word} is now ${OLD_CLASSES[word]}`)
    }
  })
}

// ---------------------------------------------------------------- the two dark blocks
function block(text, opener) {
  const at = text.indexOf(opener)
  if (at < 0) return null
  const open = text.indexOf('{', at + opener.length - 1)
  let depth = 0
  for (let i = open; i < text.length; i++) {
    if (text[i] === '{') depth++
    else if (text[i] === '}' && --depth === 0) return text.slice(open + 1, i)
  }
  return null
}
const decls = (body) => new Map([...body.matchAll(/(^|[;\s])((?:--)?[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[2], m[3].replace(/\s+/g, ' ').trim()]))
if (inScope(TOKENS)) {
  const text = noCssComments(read(TOKENS))
  const chosen = block(text, ':root[data-theme="dark"] {')
  const device = block(text, ':root:not([data-theme="light"]) {')
  if (!chosen || !device) add(TOKENS, 1, 'dark-blocks', 'cannot find both dark blocks (:root[data-theme="dark"] and :root:not([data-theme="light"]))')
  else {
    const a = decls(chosen), b = decls(device)
    for (const name of new Set([...a.keys(), ...b.keys()])) {
      if (a.get(name) === b.get(name)) continue
      const where = text.indexOf(name + ':', text.indexOf(a.has(name) ? ':root[data-theme="dark"] {' : ':root:not([data-theme="light"]) {'))
      add(TOKENS, where < 0 ? 1 : lineOf(text, where), 'dark-blocks',
        `${name}: chosen dark = ${a.get(name) ?? '(missing)'}, device dark = ${b.get(name) ?? '(missing)'}`)
    }
  }
}

// ---------------------------------------------------------------- report
const checked = [...cssFiles, ...codeFiles].filter(inScope).length
if (found.length === 0) {
  console.log(`check-styles: ${checked} files, nothing to fix.`)
  process.exit(0)
}
const byFile = new Map()
for (const f of found) byFile.set(f.file, [...(byFile.get(f.file) ?? []), f])
for (const [file, list] of byFile) {
  const counts = {}
  for (const f of list) counts[f.rule] = (counts[f.rule] ?? 0) + 1
  console.log(`${file}  ${Object.entries(counts).map(([r, n]) => `${r} ${n}`).join(', ')}`)
  if (!summary) for (const f of list.sort((x, y) => x.line - y.line)) console.log(`  ${file}:${f.line}  ${f.rule}: ${f.text}`)
}
console.log(`\ncheck-styles: ${found.length} to fix in ${byFile.size} of ${checked} files. Colours live in ${TOKENS}; breakpoints are 600, 860 and 1180px.`)
process.exit(1)
