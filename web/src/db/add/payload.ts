// The Add data form's state and the template payloads it builds. The payloads follow the frozen JSON Schemas in
// contracts/templates/ (process, bom, grid): the same shape the Excel templates produce (ingestion/contribute.py),
// so the server runs the same checks on both. tests/test_contribute.py submits payloads of exactly this shape.
import type { TemplateKind } from '../../api/client'

export const PEDIGREE = ['reliability', 'completeness', 'temporal', 'geographic', 'technological'] as const
export type PedKey = (typeof PEDIGREE)[number]
export type Pedigree = Partial<Record<PedKey, number>>

/** What a score of 1 and of 5 means, in plain words (pedigree matrix, Weidema & Wesnaes 1996; A-C-06). */
export const PEDIGREE_HINT: Record<PedKey, { label: string; best: string; worst: string }> = {
  reliability: { label: 'How it was obtained', best: 'measured and verified', worst: 'a rough estimate' },
  completeness: { label: 'How complete', best: 'all relevant sites, over a long enough period', worst: 'unknown or very few sites' },
  temporal: { label: 'How recent', best: 'less than 3 years from the year it is used for', worst: 'more than 15 years, or unknown' },
  geographic: { label: 'Which place', best: 'from the state or area studied', worst: 'from an unknown or very different area' },
  technological: { label: 'Which technology', best: 'the same process and materials', worst: 'a related process, or lab scale' },
}

/** A record picked from the database (the read-only /db API). */
export type Picked = { id: string; label: string; unit?: string; extra?: Record<string, unknown> }

export type NewSource = { id: string; title: string; publisher: string; url: string; year: string; tier: string; licence: string }
export type SourceChoice = { mode: 'existing'; picked: Picked | null } | { mode: 'new'; draft: NewSource }

export type Exchange = {
  key: number
  direction: 'input' | 'output'
  flow: Picked | null
  amount: string
  unit: string
  provider: Picked | null
  pedigree: Pedigree
  page: string
  quoted_span: string
}

export type ProcessForm = {
  source: SourceChoice
  product: { mode: 'existing'; picked: Picked | null } | { mode: 'new'; id: string; name: string; unit: string }
  id: string
  name: string
  state_code: string
  year: string
  reference_amount: string
  reference_unit: string
  tech_route: string
  gapfill_level: string
  is_synthetic: boolean
  /** one data-quality score for every row, or one per row */
  samePedigree: boolean
  pedigree: Pedigree
  exchanges: Exchange[]
}

export type BomLine = {
  key: number
  component: string
  material: Picked | null
  mass_kg: string
  origin: string
  battery_id: string
  page: string
  quoted_span: string
}

export type BomForm = {
  source: Picked | null
  page: string
  id: string
  name: string
  segment: string
  powertrain: string
  kerb_mass_kg: string
  lab_energy: string
  lab_energy_unit: string
  lab_cycle: string
  battery_kwh: string
  is_synthetic: boolean
  lines: BomLine[]
}

export type GridRow = {
  key: number
  state_code: string
  year: string
  scenario: string
  ef_production: string
  ef_consumption: string
  td_loss: string
}

export type GridForm = {
  source: Picked | null
  is_synthetic: boolean
  rows: GridRow[]
  /** optional: 24 hourly shares of charging energy for one named profile */
  charging: { on: boolean; profile: string; w: string[] }
  /** optional: 24 hourly multipliers of the annual factor for one year */
  tod: { on: boolean; year: string; pi: string[] }
}

let seq = Date.now()            // keys stay unique next to rows restored from a saved draft
export const nextKey = () => ++seq

export const emptyExchange = (direction: 'input' | 'output' = 'input'): Exchange => ({
  key: nextKey(), direction, flow: null, amount: '', unit: '', provider: null, pedigree: {}, page: '', quoted_span: '',
})
export const emptyLine = (): BomLine => ({
  key: nextKey(), component: '', material: null, mass_kg: '', origin: '', battery_id: '', page: '', quoted_span: '',
})
export const emptyRow = (): GridRow => ({
  key: nextKey(), state_code: '', year: '', scenario: '', ef_production: '', ef_consumption: '', td_loss: '',
})
const hours = () => Array.from({ length: 24 }, () => '')

export const emptyProcess = (): ProcessForm => ({
  source: { mode: 'existing', picked: null },
  product: { mode: 'existing', picked: null },
  id: '', name: '', state_code: '', year: '', reference_amount: '1', reference_unit: '', tech_route: '', gapfill_level: '',
  is_synthetic: false, samePedigree: true, pedigree: {}, exchanges: [emptyExchange('input')],
})
export const emptyBom = (): BomForm => ({
  source: null, page: '', id: '', name: '', segment: '', powertrain: '', kerb_mass_kg: '', lab_energy: '', lab_energy_unit: '',
  lab_cycle: 'MIDC', battery_kwh: '', is_synthetic: false, lines: [emptyLine()],
})
export const emptyGrid = (): GridForm => ({
  source: null, is_synthetic: false, rows: [emptyRow()],
  charging: { on: false, profile: '', w: hours() }, tod: { on: false, year: '', pi: hours() },
})

/** A lower-case id from words, as the templates require (letters, digits, '.', '_', '-'). */
export function slug(...parts: string[]): string {
  return parts.join(' ').toLowerCase().normalize('NFKD').replace(/[^a-z0-9._-]+/g, '-').replace(/^[^a-z0-9]+|-+$/g, '').slice(0, 80)
}

// ---------------------------------------------------------------- builders
// Empty text stays out of the payload, so the schema check names what is missing instead of a wrong value.
const num = (v: string): number | undefined => (v.trim() === '' || !Number.isFinite(Number(v)) ? undefined : Number(v))
const int = (v: string): number | undefined => { const n = num(v); return n === undefined ? undefined : Math.trunc(n) }
const text = (v: string): string | undefined => (v.trim() ? v.trim() : undefined)
function clean<T extends object>(o: T): T {
  return Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined)) as T
}
const sourceId = (s: SourceChoice): string | undefined => (s.mode === 'existing' ? s.picked?.id : text(s.draft.id))

function sourceRecord(s: SourceChoice): object | undefined {
  if (s.mode === 'new') {
    const d = s.draft
    return clean({ id: text(d.id), title: text(d.title), publisher: text(d.publisher), url: text(d.url), year: int(d.year), tier: int(d.tier), licence: text(d.licence) })
  }
  if (!s.picked) return undefined
  // an existing source is repeated as the database holds it (the loader keeps the stored one: ON CONFLICT DO NOTHING)
  const x = s.picked.extra ?? {}
  const str = (k: string) => (typeof x[k] === 'string' && x[k] ? (x[k] as string) : undefined)
  return clean({ id: s.picked.id, title: str('title') ?? s.picked.label, publisher: str('publisher'), url: str('url'),
    year: typeof x.year === 'number' ? x.year : undefined, tier: typeof x.tier === 'number' ? x.tier : undefined, licence: str('licence') })
}

export function processPayload(f: ProcessForm): object {
  const src = sourceId(f.source)
  const refFlow = f.product.mode === 'existing' ? f.product.picked?.id : text(f.product.id)
  const flows = f.product.mode === 'new'
    ? [clean({ id: text(f.product.id), name: text(f.product.name), kind: 'technosphere', unit: text(f.product.unit) })]
    : []
  const exchanges = f.exchanges.map((e) => clean({
    flow_id: e.flow?.id,
    direction: e.direction,
    amount: num(e.amount),
    unit: text(e.unit),
    provider_process_id: e.direction === 'input' ? e.provider?.id : undefined,
    pedigree: pedigreeOf(f.samePedigree ? f.pedigree : e.pedigree),
    provenance: clean({ source_id: src, page: text(e.page), quoted_span: text(e.quoted_span) }),
  }))
  const proc = clean({
    id: text(f.id), name: text(f.name), reference_flow_id: refFlow, reference_amount: num(f.reference_amount),
    reference_unit: text(f.reference_unit), state_code: text(f.state_code), year: int(f.year), tech_route: text(f.tech_route),
    is_synthetic: f.is_synthetic, gapfill_level: int(f.gapfill_level), exchanges,
  })
  const s = sourceRecord(f.source)
  return { template_version: '1.0', submitter: '', sources: s ? [s] : [], flows, processes: [proc] }
}

function pedigreeOf(p: Pedigree): Pedigree {
  return clean(Object.fromEntries(PEDIGREE.map((k) => [k, p[k]])) as Pedigree)
}

export function bomPayload(f: BomForm): object {
  const src = f.source?.id
  const battery = f.powertrain === 'BEV' || f.powertrain === 'strong-hybrid'
  const vehicle = clean({
    id: text(f.id), name: text(f.name), segment: text(f.segment), powertrain: text(f.powertrain), kerb_mass_kg: num(f.kerb_mass_kg),
    lab_energy: num(f.lab_energy), lab_energy_unit: text(f.lab_energy_unit), lab_cycle: text(f.lab_cycle),
    battery_kwh: battery ? num(f.battery_kwh) : undefined, is_synthetic: f.is_synthetic,
    provenance: clean({ source_id: src, page: text(f.page) }),
  })
  const bom = f.lines.map((l) => clean({
    component: text(l.component), material_flow_id: l.material?.id, mass_kg: num(l.mass_kg), origin: text(l.origin),
    battery_id: l.component === 'battery-pack' ? text(l.battery_id) : undefined,
    provenance: clean({ source_id: src, page: text(l.page), quoted_span: text(l.quoted_span) }),
  }))
  return { template_version: '1.0', submitter: '', vehicle, bom }
}

export function gridPayload(f: GridForm): object {
  const out: Record<string, unknown> = { template_version: '1.0', submitter: '', source_id: f.source?.id ?? '' }
  const rows = f.rows.map((r) => clean({
    state_code: text(r.state_code), year: int(r.year), scenario: text(r.scenario), ef_production: num(r.ef_production),
    ef_consumption: num(r.ef_consumption), td_loss: num(r.td_loss), is_synthetic: f.is_synthetic,
  }))
  if (rows.length) out.state_year = rows
  if (f.charging.on) out.charging_profile = f.charging.w.map((w, hour) => clean({ profile: text(f.charging.profile), hour, w: num(w) }))
  if (f.tod.on) out.tod_profile = f.tod.pi.map((pi, hour) => clean({ year: int(f.tod.year), hour, pi: num(pi) }))
  return out
}

export function payloadOf(kind: TemplateKind, forms: { process: ProcessForm; bom: BomForm; grid: GridForm }): object {
  return kind === 'process' ? processPayload(forms.process) : kind === 'bom' ? bomPayload(forms.bom) : gridPayload(forms.grid)
}

/** Mean of the scores given, for the hint next to the pedigree pickers. */
export function pedigreeMean(p: Pedigree): number | null {
  const v = PEDIGREE.map((k) => p[k]).filter((x): x is number => typeof x === 'number')
  return v.length === PEDIGREE.length ? v.reduce((a, b) => a + b, 0) / v.length : null
}
