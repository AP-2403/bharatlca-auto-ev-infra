// Plain-word labels of the Add data and Submissions screens.
import type { Schemas, TemplateKind } from '../../api/client'

type Check = Schemas['CheckResult']

export const KIND: Record<TemplateKind, { title: string; short: string; blurb: string }> = {
  process: {
    title: 'A process',
    short: 'Process',
    blurb: 'How something is made: what goes in, what comes out, and where each number comes from.',
  },
  bom: {
    title: 'A vehicle and its parts',
    short: 'Vehicle parts',
    blurb: 'One vehicle with its bill of materials: each part, its material, weight and origin.',
  },
  grid: {
    title: 'Grid factors',
    short: 'Grid factors',
    blurb: 'Emissions per kWh of electricity for states and years, and optional hourly profiles.',
  },
}
export const kindLabel = (k: string) => (KIND as Record<string, { short: string }>)[k]?.short ?? k

/** What each automatic check looks at, in plain words. The server's own message is shown under it. */
const CHECK_TITLE: Record<string, string> = {
  schema: 'Everything required is filled in, in the right form',
  reference: 'Links point to records that exist',
  provenance: 'Every value names a known source',
  unit: 'Units fit the flow they measure',
  range: 'Values are in a plausible range',
  geography: 'The place is a known state or region',
  gapfill: 'The gap-filling level matches the data',
  conflict: 'Values from different sources agree well enough',
  unique_id: 'The id is new',
  licence: 'The source licence may be shared openly',
  completeness: 'Nothing needed is missing',
  balance: 'Hourly shares add up',
  mass_balance: 'The parts add up to the vehicle weight',
  semantic: 'Overall consistency',
  outlier: 'Compared with earlier values', quote: 'Quote on the cited page',
}
/** A check that only flags a value for the reviewer: it does not refuse the template, the reviewer writes a note (A-C-10). */
export const isFlag = (c: { passed: boolean; severity?: string }) => !c.passed && c.severity === 'flag'
export const flagCount = (checks: { passed: boolean; severity?: string }[] | null | undefined) => (checks ?? []).filter(isFlag).length
export const checkTitle = (c: string) => CHECK_TITLE[c] ?? c.replace(/_/g, ' ')

const PART: Record<string, string> = {
  processes: 'process', exchanges: 'input or output', sources: 'source', flows: 'new product', bom: 'part',
  state_year: 'row', charging_profile: 'charging hour', tod_profile: 'time-of-day hour', provenance: 'source details',
  pedigree: 'data quality', vehicle: 'vehicle', candidates: 'other value',
}

/** Template field names as the form calls them (forms.tsx), for messages that name a field. */
const FIELD: Record<string, string> = {
  ef_production: 'per kWh generated', ef_consumption: 'per kWh used', td_loss: 'lost in transmission',
  state_code: 'place', source_id: 'source', flow_id: 'what goes in or comes out', provider_process_id: 'made by',
  quoted_span: 'quoted words', reference_flow_id: 'product', reference_amount: 'amount made', reference_unit: 'unit of that amount',
  gapfill_level: 'how the gap was filled', tech_route: 'technology or route', is_synthetic: 'made-up test data',
  kerb_mass_kg: 'kerb weight', lab_energy: 'energy use on the test cycle', lab_energy_unit: 'energy unit', lab_cycle: 'test cycle',
  battery_kwh: 'battery size', battery_id: 'battery id', segment: 'kind of vehicle', material_flow_id: 'material',
  mass_kg: 'weight', origin: 'made in', component: 'part',
}
export const fieldLabel = (k: string) => FIELD[k] ?? k.replace(/_/g, ' ')
// only names with an underscore are swapped inside free text: a plain word may be part of an id or a sentence
const FIELD_IN_TEXT = new RegExp(`\\b(${Object.keys(FIELD).filter((k) => k.includes('_')).join('|')})\\b`, 'g')

/** A check message in the form's own words. The server counts rows from 0 and uses template field names
 *  ("state_year row 0: ef_production 2.0 ..."); the form counts from 1 and names fields in words ("Row 1: per kWh
 *  generated 2.0 ..."). Schema messages ("processes/0/exchanges/1: 'amount' is a required property") get the same
 *  treatment. The server's original stays available as a tooltip (CheckList). */
export function plainMessage(c: Check): string {
  const msg = c.message ?? ''
  const m = /^(.*?): (.*)$/s.exec(msg)
  if (c.check !== 'schema' || !m) {
    return msg
      .replace(/\bstate_year row (\d+)/g, (_, n) => `Row ${Number(n) + 1}`)
      .replace(/\bbom line (\d+)/g, (_, n) => `Part ${Number(n) + 1}`)
      .replace(/ exchange (\d+)/g, (_, n) => `, input or output ${Number(n) + 1}`)
      .replace(/\btod_profile\b/g, 'time-of-day profile')
      .replace(FIELD_IN_TEXT, (k) => fieldLabel(k))
  }
  const where: string[] = []
  const bits = m[1] === '(root)' ? [] : m[1].split('/')
  for (let i = 0; i < bits.length; i++) {
    const name = PART[bits[i]] ?? fieldLabel(bits[i])
    const n = bits[i + 1] !== undefined && /^\d+$/.test(bits[i + 1]) ? Number(bits[++i]) + 1 : null
    where.push(n !== null && !['process', 'source', 'new product'].includes(name) ? `${name} ${n}` : name)
  }
  let what = m[2]
  const req = /^'([^']+)' is a required property$/.exec(what)
  if (req) what = `${fieldLabel(req[1])} is missing`
  else if (/does not match '\^\[a-z0-9\]/.test(what)) what = 'use lower-case letters, digits and - . _ only'
  else if (/is too short$/.test(what) || /should be non-empty/.test(what)) what = 'add at least one'
  return `${where.length ? `${where.join(', ')}: ` : ''}${what}`
}

/** Plain words for a file that the server could not read (POST /contribute/check or /contribute with a file).
 *  The server answers 422 "could not read the template: <reason>", where the reason may be a bare Python error
 *  ("'year'" for an empty needed cell, "'Worksheet state_year does not exist.'" for another kind's workbook).
 *  Returns null when the error is not about reading the file, so the caller shows its usual note. */
export function fileError(e: Error, kind: TemplateKind, maxBytes: number): { title: string; text: string } | null {
  const status = (e as { status?: unknown }).status
  if (status === 413) {
    return { title: 'The file is too large.', text: `A file can be up to ${Math.round(maxBytes / 1e6)} MB. Split the data over two or more files and send each one.` }
  }
  if (status !== 422) return null
  const m = /^could not read the template: (.*)$/s.exec(e.message)
  if (!m) return { title: 'The file could not be read.', text: e.message }
  const raw = m[1].trim()
  const quoted = /^'(.*)'$/s.exec(raw)                                  // str(KeyError(x)) is x in quotes
  const why = quoted ? quoted[1] : raw
  const what = KIND[kind].title.toLowerCase()
  const sheet = /^Worksheet (.+?) does not exist\.?$/.exec(why)
  if (sheet) {
    return { title: 'This file is not the right template.', text: `It has no “${sheet[1]}” sheet, so it is not the template for ${what}. Download the template on this page, fill it in, and upload that file.` }
  }
  if (quoted && /^[A-Za-z0-9_]+$/.test(why)) {
    return { title: 'Something needed is empty in the file.', text: `A row has no value in the “${why}” column (${fieldLabel(why)}). Fill it in on every row, then upload the file again.` }
  }
  const notNumber = /^(?:could not convert string to float|invalid literal for int\(\) with base 10): '(.*)'$/s.exec(why)
  if (notNumber) {
    return { title: 'A number in the file could not be read.', text: `“${notNumber[1]}” is not a number. Columns such as amounts, weights and years need plain numbers.` }
  }
  if (/^(Expecting|Unterminated|Extra data|Invalid control character)/.test(why)) {
    return { title: 'The file could not be read.', text: 'The .json file is not valid JSON. Save it again from the template, or upload the .xlsx instead.' }
  }
  return { title: 'The file could not be read.', text: why }
}

export const STATUS: Record<string, { label: string; tone: 'wait' | 'ok' | 'bad' | 'done' }> = {
  submitted: { label: 'Submitted', tone: 'wait' },
  checks_failed: { label: 'Checks failed', tone: 'bad' },
  checks_passed: { label: 'Waiting for review', tone: 'wait' },
  approved: { label: 'Approved', tone: 'ok' },
  rejected: { label: 'Rejected', tone: 'bad' },
  released: { label: 'Published', tone: 'done' },
}

