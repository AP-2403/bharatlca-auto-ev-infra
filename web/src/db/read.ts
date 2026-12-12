// Plain helpers of the database's reading screens (no React): links between tables, exact filters for
// click-throughs, the change log in plain words, and numbered options in column comments.
import type { DbTable } from '../api/db'

/** Group keys and frequent values longer than this arrive cut short with "…" (api/dbexplorer.py: _jsonable(v, 200)). */
export const KEY_MAX_CHARS = 200

/** The table-browser filter (column:op:value) that selects exactly the rows whose `column` holds `key`, or null when
 *  no exact filter can be written for it, so the caller offers no click-through instead of a wrong one:
 *  - text longer than KEY_MAX_CHARS: the API sent only its start, which matches no row;
 *  - JSON (`category` 'json'): written as JSON text, which PostgreSQL compares as JSON, unless a string inside it
 *    was cut short; arrays and other values the filter's text form cannot carry are not offered. */
export function exactFilter(column: string, key: unknown, category?: string): string | null {
  if (key === null || key === undefined) return `${column}:null`
  if (category === 'json') return cutShort(key) ? null : `${column}:eq:${JSON.stringify(key)}`
  if (category === 'array' || typeof key === 'object') return null
  if (typeof key === 'string' && key.length > KEY_MAX_CHARS) return null
  return `${column}:eq:${String(key)}`
}

function cutShort(v: unknown): boolean {
  if (typeof v === 'string') return v.length > KEY_MAX_CHARS
  if (Array.isArray(v)) return v.some(cutShort)
  if (v && typeof v === 'object') return Object.values(v).some(cutShort)       // keys are never cut
  return false
}

/** column name -> the table its foreign key points to (single-column links, which is every link here). */
export function linkTargets(t: Pick<DbTable, 'foreign_keys'>): Record<string, string> {
  const out: Record<string, string> = {}
  for (const fk of t.foreign_keys) if (fk.columns.length === 1) out[fk.columns[0]] = fk.table
  return out
}

// ---------------------------------------------------------------- change log in plain words
// audit_log keeps machine words (actions such as "signoff_source", actors such as "etl:ingestion.etl.brsr"). The
// screens show them through these tables. People's names are shown only to accounts that add or review data
// (editor and admin); a guest or a read-only account sees "A reviewer" or "A contributor" instead.
// The API still sends the stored actor (the JSON download keeps it); masking it there is the API's work.

const ACTIONS: Record<string, string> = {
  signoff_source: 'Signed off a source',
  load_template: 'Imported data',
  n3_extracted: 'Read a value from a document',
  n3_rechecked: 'Checked a read value again',
  n3_approved: 'Approved a read value',
  n3_rejected: 'Rejected a read value',
  n3_re_extract: 'Asked for the value to be read again',
  '1_template_submitted': 'Sent data for review',
  '2_checks_run': 'Ran the checks',
  '3_dq_scored': 'Scored the data quality',
  '4_approved': 'Approved a submission',
  '4_rejected': 'Rejected a submission',
  '5_released': 'Released a submission',
  release: 'Published a release',
}
/** An audit action in words: "Signed off a source". Unknown ones read as their words, capitalised. */
export function actionLabel(action: string): string {
  if (ACTIONS[action]) return ACTIONS[action]
  const words = action.replace(/^\d+_/, '').replaceAll('_', ' ').trim()
  return words ? words[0].toUpperCase() + words.slice(1) : 'Change'
}
/** "bad" for refusals and removals, "good" for approvals and sign-offs, "" otherwise: the colour of the dot. */
export function actionTone(action: string): 'good' | 'bad' | '' {
  return /reject|delete|remove/.test(action) ? 'bad' : /sign|approve|accept|release/.test(action) ? 'good' : ''
}

const KINDS: Record<string, string> = {
  source: 'source', bom: 'bill of materials', submission: 'submission', review_item: 'value to review',
  release: 'release', process: 'process', provenance: 'provenance record',
}
/** A kind of record in words: "bill of materials". */
export const kindLabel = (objectType: string) => KINDS[objectType] ?? objectType.replaceAll('_', ' ')

/** A field name from a change in words: "values_approved" -> "values approved". */
export const keyLabel = (key: string) => key.replaceAll('_', ' ')

export type Actor = { label: string; machine: boolean; hidden: boolean }
/** Who made a change, as a viewer may see it. `canSeeNames`: editors and admins. */
export function actorOf(actor: string, action: string, canSeeNames: boolean): Actor {
  if (actor.startsWith('etl:') || actor === 'system') return { label: actor === 'system' ? 'Automatic step' : 'Automated import', machine: true, hidden: false }
  if (action.startsWith('n3_') && (actor === 'n3' || action === 'n3_extracted' || action === 'n3_rechecked')) return { label: 'Automatic reader', machine: true, hidden: false }
  if (canSeeNames) return { label: actor, machine: false, hidden: false }
  return { label: /submitted|load/.test(action) ? 'A contributor' : 'A reviewer', machine: false, hidden: true }
}

// ---------------------------------------------------------------- column comments
/** A column comment that lists numbered options ("How the data was filled in: 1 Indian value …, 2 …, 3 …") split
 *  into its intro and the options, or null when it is ordinary text. Needs three or more options numbered 1, 2, 3…
 *  The comments themselves stay as stored; only their display changes. */
export function optionList(text: string): { intro: string; items: { n: string; text: string }[] } | null {
  const colon = text.indexOf(':')
  if (colon < 0) return null
  const rest = text.slice(colon + 1).trim().replace(/\.$/, '')
  const parts = rest.split(/,\s+(?=\d+\s)/)
  const items = parts.map((p) => /^(\d+)\s+(.+)$/.exec(p.trim())).filter((m): m is RegExpExecArray => !!m).map((m) => ({ n: m[1], text: m[2] }))
  if (items.length < 3 || items.length !== parts.length || items.some((it, i) => Number(it.n) !== i + 1)) return null
  return { intro: text.slice(0, colon + 1), items }
}
