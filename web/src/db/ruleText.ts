// A table rule (a PostgreSQL CHECK constraint, as pg_get_constraintdef prints it) in plain words, for the Schema
// view. Anything this does not recognise is shown as the rule itself with the type casts removed, never guessed.

type Phrase = { must: string; when: string }

/** Remove one pair of brackets that wraps the whole text. */
function unwrap(s: string): string {
  let t = s.trim()
  for (;;) {
    if (!t.startsWith('(') || !t.endsWith(')')) return t
    let depth = 0
    let wraps = true
    for (let i = 0; i < t.length; i++) {
      if (t[i] === '(') depth++
      else if (t[i] === ')' && --depth === 0 && i < t.length - 1) { wraps = false; break }
    }
    if (!wraps) return t
    t = t.slice(1, -1).trim()
  }
}

/** Split on a keyword that stands outside every bracket and quote. */
function splitTop(s: string, word: 'AND' | 'OR'): string[] {
  const out: string[] = []
  let depth = 0
  let quote = false
  let from = 0
  for (let i = 0; i < s.length; i++) {
    const c = s[i]
    if (c === "'") quote = !quote
    if (quote) continue
    if (c === '(' || c === '[') depth++
    else if (c === ')' || c === ']') depth--
    else if (depth === 0 && s.startsWith(` ${word} `, i)) { out.push(s.slice(from, i)); from = i + word.length + 2; i = from - 1 }
  }
  out.push(s.slice(from))
  return out.map((p) => p.trim())
}

const clean = (sql: string) => sql.replace(/::[a-z_]+(?: [a-z]+)*(?:\[\])?/g, '').replace(/\((-?\d+(?:\.\d+)?)\)/g, '$1')
const value = (v: string) => v.trim().replace(/^'(.*)'$/, '$1')
const items = (list: string) => (list.match(/'[^']*'|-?\d+(?:\.\d+)?/g) ?? []).map(value)
const orList = (xs: string[]) => (xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} or ${xs[xs.length - 1]}`)

const COMPARE: Record<string, string> = { '>': 'above', '>=': 'at least', '<': 'below', '<=': 'at most', '=': 'exactly', '<>': 'different from' }

/** What a text pattern asks for, for the patterns this database uses. */
function pattern(re: string): string {
  if (re === '^https?://') return 'a web address starting with http:// or https://'
  const hex = /^\^\[0-9a-f\]\{(\d+)\}\$$/.exec(re)
  if (hex) return `a fingerprint of ${hex[1]} characters (digits and the letters a to f)`
  if (re === '^(IN|IN-[A-Z]{2}|GLO|RoW)$') return 'IN (all India), IN- followed by two capital letters (a state), GLO (global) or RoW (rest of the world)'
  return `text matching the pattern ${re}`
}

function atom(raw: string): Phrase | null {
  const s = unwrap(raw)
  let m: RegExpExecArray | null
  if ((m = /^(\w+) = ANY \(ARRAY\[(.*)\]\)$/.exec(s))) {
    const xs = items(m[2])
    return { must: `${m[1]} must be one of: ${xs.join(', ')}`, when: `${m[1]} is ${orList(xs)}` }
  }
  if ((m = /^(\w+) <> ALL \(ARRAY\[(.*)\]\)$/.exec(s))) {
    const xs = items(m[2])
    return { must: `${m[1]} must not be ${orList(xs)}`, when: `${m[1]} is not ${orList(xs)}` }
  }
  if ((m = /^(\w+) IS (NOT )?NULL$/.exec(s))) {
    return m[2] ? { must: `${m[1]} must be filled in`, when: `${m[1]} is filled in` } : { must: `${m[1]} must be left empty`, when: `${m[1]} is empty` }
  }
  if ((m = /^COALESCE\((\w+), 0\) > 0$/.exec(s))) return { must: `${m[1]} must be filled in and above 0`, when: `${m[1]} is above 0` }
  if ((m = /^\((\w+) IS NULL\) = \((\w+) IS NULL\)$/.exec(s))) {
    const t = `${m[1]} and ${m[2]} are filled in together, or both left empty`
    return { must: t, when: t }
  }
  if ((m = /^(\w+) ~ '(.*)'$/.exec(s))) return { must: `${m[1]} must be ${pattern(m[2])}`, when: `${m[1]} is ${pattern(m[2])}` }
  if ((m = /^(\w+) (>=|<=|<>|>|<|=) ('[^']*'|-?\d+(?:\.\d+)?)$/.exec(s))) {
    const text = m[3].startsWith("'")
    const how = text && m[2] === '=' ? '' : `${COMPARE[m[2]]} `
    return { must: `${m[1]} must be ${how}${value(m[3])}`, when: `${m[1]} is ${how}${value(m[3])}` }
  }
  return null
}

function phrase(raw: string): Phrase | null {
  const s = unwrap(raw)
  const ors = splitTop(s, 'OR')
  if (ors.length > 1) {
    const first = unwrap(ors[0])
    const rest = ors.slice(1).map(phrase)
    if (rest.some((r) => r === null)) return null
    const then = (rest as Phrase[]).map((r) => r.must).join(' or ')
    let m: RegExpExecArray | null
    let text: string
    if ((m = /^(\w+) IS NULL$/.exec(first))) {
      const same = then.startsWith(`${m[1]} must be `) && rest.length === 1
      text = `${m[1]} may be left empty; if it is given, ${same ? `it${then.slice(m[1].length)}` : then}`
    } else if ((m = /^(\w+) <> ALL \(ARRAY\[(.*)\]\)$/.exec(first))) {
      text = `When ${m[1]} is ${orList(items(m[2]))}, ${then}`
    } else {
      const a = atom(first)
      if (!a) return null
      text = `Unless ${a.when}, ${then}`
    }
    return { must: text, when: text }
  }
  const ands = splitTop(s, 'AND')
  if (ands.length === 2) {                                   // x >= a AND x <= b reads as "between a and b"
    const lo = /^(\w+) >= (-?\d+(?:\.\d+)?)$/.exec(unwrap(ands[0]))
    const hi = /^(\w+) <= (-?\d+(?:\.\d+)?)$/.exec(unwrap(ands[1]))
    if (lo && hi && lo[1] === hi[1]) return { must: `${lo[1]} must be between ${lo[2]} and ${hi[2]}`, when: `${lo[1]} is between ${lo[2]} and ${hi[2]}` }
  }
  if (ands.length > 1) {
    const parts = ands.map(phrase)
    if (parts.some((p) => p === null)) return null
    return { must: (parts as Phrase[]).map((p) => p.must).join(', and '), when: (parts as Phrase[]).map((p) => p.when).join(' and ') }
  }
  return atom(s)
}

/** The rule in plain words, and whether it was understood (false: `text` is the rule itself, tidied). */
export function ruleText(definition: string): { text: string; plain: boolean } {
  const body = clean(definition).replace(/^CHECK\s*/i, '')
  const p = phrase(body)
  if (!p) return { text: unwrap(body), plain: false }
  return { text: `${p.must}.`, plain: true }                 // a column name keeps its own spelling, even first
}
