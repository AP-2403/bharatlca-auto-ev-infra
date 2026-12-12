// "Fill it in here": guided forms for the three templates. Each edits its form state (payload.ts), which is turned
// into the template payload only when it is checked or submitted.
import { useEffect, useRef } from 'react'
import type { Schemas } from '../../api/client'
import { fmtInt } from '../shared'
import { Check, Choice, PedigreePicker, Section, Text, Toggle } from './fields'
import {
  emptyExchange, emptyLine, emptyRow, slug,
  type BomForm, type BomLine, type Exchange, type GridForm, type GridRow, type NewSource, type ProcessForm,
} from './payload'
import Picker from './Picker'

export type Options = Schemas['ContributeOptions']
export type State = Schemas['State']

const TIER_LABEL: Record<number, string> = { 1: 'Tier 1: official Indian data', 2: 'Tier 2: Indian disclosure or literature', 3: 'Tier 3: international proxy' }
const SEGMENT: Record<string, string> = { 'compact-car': 'Compact car', 'L5-e3W': 'Electric three-wheeler (L5)', 'L5-CNG-3W': 'CNG three-wheeler (L5)', '2W': 'Two-wheeler', bus: 'Bus' }
const PROFILE: Record<string, string> = { home_night: 'Home, at night', workplace_solar_noon: 'Workplace, around noon', depot: 'Depot' }
const UNITS = ['kg', 't', 'g', 'kWh', 'MJ', 'L', 'm3', 'item', 'km']
const opts = (xs: (string | number)[], label?: Record<string, string>) => xs.map((x) => ({ value: String(x), label: label?.[String(x)] ?? String(x) }))
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

function places(states: State[]) {
  return [{ value: 'IN', label: 'India (national)' }, ...states.map((s) => ({ value: s.code, label: s.name })),
    { value: 'GLO', label: 'Global (proxy)' }, { value: 'RoW', label: 'Rest of the world (proxy)' }]
}

/** An id field that offers an id made from the name. */
function IdField({ label, value, onChange, suggest }: { label: string; value: string; onChange: (v: string) => void; suggest: string }) {
  return (
    <Text label={label} value={value} onChange={(v) => onChange(v.toLowerCase())} placeholder={suggest || 'lower-case-words'}
      hint={value || !suggest ? 'Lower-case letters, digits and - . _ only. It must be new.'
        : <>Suggested: <code>{suggest}</code>{' '}<button type="button" className="db-link" onClick={() => onChange(suggest)}>Use it</button></>} />
  )
}

function Rows<T extends { key: number }>({ rows, render, onRemove, title }: { rows: T[]; render: (r: T, i: number) => React.ReactNode; onRemove: (key: number) => void; title: (i: number) => string }) {
  // "Remove" takes its own row away: the focus goes to the title of the row now in its place (or the last row)
  const list = useRef<HTMLOListElement>(null)
  const removedAt = useRef<number | null>(null)
  useEffect(() => {
    const at = removedAt.current
    if (at === null) return
    removedAt.current = null
    const heads = list.current?.querySelectorAll<HTMLElement>('.db-row-title')
    if (heads?.length) heads[Math.min(at, heads.length - 1)].focus()
  }, [rows.length])
  return (
    <ol className="db-rows" ref={list}>
      {rows.map((r, i) => (
        <li key={r.key} className="db-row">
          <div className="db-row-head">
            <span className="db-row-title" tabIndex={-1}>{title(i)}</span>
            {rows.length > 1 && <button type="button" className="db-link" onClick={() => { removedAt.current = i; onRemove(r.key) }} aria-label={`Remove ${title(i).toLowerCase()}`}>Remove</button>}
          </div>
          {render(r, i)}
        </li>
      ))}
    </ol>
  )
}

// ---------------------------------------------------------------- process
export function ProcessFields({ f, set, o, states }: { f: ProcessForm; set: (p: Partial<ProcessForm>) => void; o: Options; states: State[] }) {
  const src = f.source
  const draft = src.mode === 'new' ? src.draft : null
  const setDraft = (p: Partial<NewSource>) => draft && set({ source: { mode: 'new', draft: { ...draft, ...p } } })
  const prod = f.product
  const productUnit = prod.mode === 'existing' ? prod.picked?.unit ?? '' : prod.unit
  const setEx = (key: number, p: Partial<Exchange>) => set({ exchanges: f.exchanges.map((e) => (e.key === key ? { ...e, ...p } : e)) })
  const stateName = (c: string) => places(states).find((p) => p.value === c)?.label ?? c
  return (
    <>
      <Section n={1} title="Where the numbers come from" sub="One document for this process. Every value below cites it with a page and the words it rests on.">
        <Toggle label="Source" value={src.mode} onChange={(m) => set({ source: m === 'existing' ? { mode: 'existing', picked: null }
          : { mode: 'new', draft: { id: '', title: '', publisher: '', url: '', year: '', tier: '', licence: '' } } })}
          options={[{ value: 'existing', label: 'A source in the database' }, { value: 'new', label: 'A new source' }]} />
        {src.mode === 'existing'
          ? <Picker table="source" label="Source" value={src.picked} onChange={(p) => set({ source: { mode: 'existing', picked: p } })} placeholder="Type a title, publisher or id" />
          : draft && (
            <div className="db-form-grid">
              <Text label="Title" value={draft.title} onChange={(v) => setDraft({ title: v })} wide />
              <Text label="Publisher" value={draft.publisher} onChange={(v) => setDraft({ publisher: v })} />
              <Text label="Year" type="number" inputMode="numeric" value={draft.year} onChange={(v) => setDraft({ year: v })} />
              <Text label="Web address" type="url" value={draft.url} onChange={(v) => setDraft({ url: v })} placeholder="https://" wide />
              <Choice label="Kind of source" value={draft.tier} onChange={(v) => setDraft({ tier: v })} options={o.tiers.map((t) => ({ value: String(t), label: TIER_LABEL[t] ?? `Tier ${t}` }))} />
              <Choice label="Licence" value={draft.licence} onChange={(v) => setDraft({ licence: v })} options={opts(o.licences)}
                hint="Only licences that allow the data to be shared openly. No licensed database is redistributed." />
              <IdField label="Source id" value={draft.id} onChange={(v) => setDraft({ id: v })} suggest={slug(draft.publisher.split(' ')[0] ?? '', draft.title, draft.year).slice(0, 48)} />
            </div>
          )}
      </Section>

      <Section n={2} title="What is made" sub="The product of this process and how much of it the numbers below describe.">
        <Toggle label="Product" value={prod.mode} onChange={(m) => set({ product: m === 'existing' ? { mode: 'existing', picked: null } : { mode: 'new', id: '', name: '', unit: '' } })}
          options={[{ value: 'existing', label: 'A product in the database' }, { value: 'new', label: 'A new product' }]} />
        {prod.mode === 'existing'
          ? <Picker table="flow" label="Product" filters={['kind:eq:technosphere']} value={prod.picked}
              onChange={(p) => set({ product: { mode: 'existing', picked: p }, reference_unit: f.reference_unit || p?.unit || '' })} />
          : (
            <div className="db-form-grid">
              <Text label="Product name" value={prod.name} onChange={(v) => set({ product: { ...prod, name: v } })} wide />
              <Choice label="Measured in" value={prod.unit} onChange={(v) => set({ product: { ...prod, unit: v }, reference_unit: f.reference_unit || v })} options={opts(UNITS)} />
              <IdField label="Product id" value={prod.id} onChange={(v) => set({ product: { ...prod, id: v } })} suggest={slug(prod.name)} />
            </div>
          )}
        <div className="db-form-grid">
          <Text label="Process name" value={f.name} onChange={(v) => set({ name: v })} placeholder="e.g. Bracket, pressed, Maharashtra" wide />
          <Choice label="Place" value={f.state_code} onChange={(v) => set({ state_code: v })} options={places(states)} />
          <Text label="Year" type="number" inputMode="numeric" value={f.year} onChange={(v) => set({ year: v })} />
          <Text label="Amount made" type="number" inputMode="decimal" value={f.reference_amount} onChange={(v) => set({ reference_amount: v })}
            hint="The inputs and outputs below are for this much product." />
          <Choice label="Unit of that amount" value={f.reference_unit} onChange={(v) => set({ reference_unit: v })} options={opts([...new Set([productUnit, ...UNITS].filter(Boolean))])} />
          <IdField label="Process id" value={f.id} onChange={(v) => set({ id: v })} suggest={slug(f.name || (prod.mode === 'new' ? prod.name : prod.picked?.label ?? ''), f.state_code, f.year)} />
          <Choice label="How the gap was filled" value={f.gapfill_level} onChange={(v) => set({ gapfill_level: v })}
            options={o.gapfill_levels.map((g) => ({ value: String(g.level), label: `${g.level}. ${g.label}` }))}
            hint="A source from outside India, or a place outside India, means level 4 or worse." />
          <Text label="Technology or route (optional)" value={f.tech_route} onChange={(v) => set({ tech_route: v })} placeholder="e.g. BF-BOF" />
        </div>
        <Check label="This is made-up test data" hint="(marked as synthetic everywhere and never approved as real data)" checked={f.is_synthetic} onChange={(v) => set({ is_synthetic: v })} />
      </Section>

      <Section n={3} title="Inputs and outputs" sub={`What goes in and comes out to make ${f.reference_amount || '…'} ${f.reference_unit || ''} of the product${f.state_code ? ` in ${stateName(f.state_code)}` : ''}.`}>
        <Rows rows={f.exchanges} onRemove={(k) => set({ exchanges: f.exchanges.filter((e) => e.key !== k) })}
          title={(i) => `${f.exchanges[i].direction === 'input' ? 'Input' : 'Output'} ${i + 1}`}
          render={(e) => (
            <>
              <Toggle label="Goes in or comes out" value={e.direction} onChange={(d) => setEx(e.key, { direction: d, provider: d === 'output' ? null : e.provider })}
                options={[{ value: 'input', label: 'Goes in' }, { value: 'output', label: 'Comes out' }]} />
              <div className="db-form-grid">
                <Picker table="flow" label={e.direction === 'input' ? 'What goes in' : 'What comes out'} value={e.flow}
                  onChange={(p) => setEx(e.key, { flow: p, unit: e.unit || p?.unit || '', provider: null })} />
                <Text label="Amount" type="number" inputMode="decimal" value={e.amount} onChange={(v) => setEx(e.key, { amount: v })} />
                <Choice label="Unit" value={e.unit} onChange={(v) => setEx(e.key, { unit: v })} options={opts([...new Set([e.flow?.unit ?? '', ...UNITS].filter(Boolean))])} />
                {e.direction === 'input' && e.flow && e.flow.extra?.kind !== 'elementary' && (
                  <Picker table="process" label="Made by (optional)" filters={[`reference_flow:eq:${e.flow.id}`]} value={e.provider}
                    onChange={(p) => setEx(e.key, { provider: p })} hint="The process that supplies it. Leave empty and the engine picks one by the gap-filling order." />
                )}
                <Text label="Page" value={e.page} onChange={(v) => setEx(e.key, { page: v })} placeholder="e.g. 42" />
                <Text label="Quoted words" value={e.quoted_span} onChange={(v) => setEx(e.key, { quoted_span: v })} wide
                  hint="The exact words or number on that page, so anyone can find it again." />
              </div>
              {!f.samePedigree && <PedigreePicker title="Data quality of this value" value={e.pedigree} onChange={(p) => setEx(e.key, { pedigree: p })} />}
            </>
          )} />
        <div className="db-row-add">
          <button type="button" className="db-btn" onClick={() => set({ exchanges: [...f.exchanges, emptyExchange('input')] })}>+ Add an input</button>
          <button type="button" className="db-btn" onClick={() => set({ exchanges: [...f.exchanges, emptyExchange('output')] })}>+ Add an output</button>
        </div>
      </Section>

      <Section n={4} title="Data quality" sub="Five scores from 1 (best) to 5 (worst). Their average is the proposed data-quality score.">
        <Toggle label="Scores" value={f.samePedigree ? 'same' : 'each'} onChange={(v) => set({ samePedigree: v === 'same' })}
          options={[{ value: 'same', label: 'Same for every value' }, { value: 'each', label: 'One set per value' }]} />
        {f.samePedigree ? <PedigreePicker value={f.pedigree} onChange={(p) => set({ pedigree: p })} />
          : <p className="db-hint">Set the scores under each input and output above.</p>}
      </Section>
    </>
  )
}

// ---------------------------------------------------------------- vehicle + parts
export function BomFields({ f, set, o }: { f: BomForm; set: (p: Partial<BomForm>) => void; o: Options }) {
  const units = o.bom.lab_energy_ranges.filter((r) => r.powertrain === f.powertrain)
  const range = units.find((r) => r.unit === f.lab_energy_unit)
  const battery = f.powertrain === 'BEV' || f.powertrain === 'strong-hybrid'
  const setLine = (key: number, p: Partial<BomLine>) => set({ lines: f.lines.map((l) => (l.key === key ? { ...l, ...p } : l)) })
  const total = f.lines.reduce((a, l) => a + (Number(l.mass_kg) || 0), 0)
  const kerb = Number(f.kerb_mass_kg) || 0
  const dev = kerb ? total / kerb - 1 : null
  const tol = o.bom.mass_balance_tolerance
  return (
    <>
      <Section n={1} title="Where the numbers come from" sub="The source must already be in the database. To add a new one, add a process with it first.">
        <div className="db-form-grid">
          <Picker table="source" label="Source" value={f.source} onChange={(p) => set({ source: p })} placeholder="Type a title, publisher or id" />
          <Text label="Page of the vehicle facts" value={f.page} onChange={(v) => set({ page: v })} />
        </div>
      </Section>

      <Section n={2} title="The vehicle">
        <div className="db-form-grid">
          <Text label="Name" value={f.name} onChange={(v) => set({ name: v })} placeholder="e.g. Compact BEV, 30 kWh" wide />
          <IdField label="Vehicle id" value={f.id} onChange={(v) => set({ id: v })} suggest={slug(f.name)} />
          <Choice label="Kind of vehicle" value={f.segment} onChange={(v) => set({ segment: v })} options={opts(o.bom.segments, SEGMENT)} />
          <Choice label="Powertrain" value={f.powertrain} onChange={(v) => set({ powertrain: v, lab_energy_unit: '' })} options={opts(o.bom.powertrains)} />
          <Text label="Kerb weight (kg)" type="number" inputMode="decimal" value={f.kerb_mass_kg} onChange={(v) => set({ kerb_mass_kg: v })} />
          <Text label="Energy use on the test cycle" type="number" inputMode="decimal" value={f.lab_energy} onChange={(v) => set({ lab_energy: v })}
            hint={range ? `Plausible: ${range.min.toPrecision(2)} to ${range.max.toPrecision(2)} ${range.unit}` : 'Per km, as measured on the test cycle.'} />
          <Choice label="Energy unit" value={f.lab_energy_unit} onChange={(v) => set({ lab_energy_unit: v })}
            options={opts(units.length ? units.map((u) => u.unit) : o.bom.lab_energy_units)} empty={f.powertrain ? 'Choose…' : 'Choose a powertrain first'} />
          <Choice label="Test cycle" value={f.lab_cycle} onChange={(v) => set({ lab_cycle: v })} options={opts(o.bom.lab_cycles)} />
          {battery && <Text label="Battery size (kWh)" type="number" inputMode="decimal" value={f.battery_kwh} onChange={(v) => set({ battery_kwh: v })} />}
        </div>
        <Check label="This is made-up test data" hint="(marked as synthetic everywhere)" checked={f.is_synthetic} onChange={(v) => set({ is_synthetic: v })} />
      </Section>

      <Section n={3} title="Parts" sub="Each part with its main material and weight. Materials are measured in kg.">
        <Rows rows={f.lines} onRemove={(k) => set({ lines: f.lines.filter((l) => l.key !== k) })} title={(i) => `Part ${i + 1}`}
          render={(l) => (
            <div className="db-form-grid">
              <Choice label="Part" value={l.component} onChange={(v) => setLine(l.key, { component: v })} options={opts(o.bom.components, Object.fromEntries(o.bom.components.map((c) => [c, cap(c.replace(/-/g, ' '))])))} />
              <Picker table="flow" label="Material" filters={['unit:eq:kg', 'kind:eq:technosphere']} value={l.material} onChange={(p) => setLine(l.key, { material: p })} />
              <Text label="Weight (kg)" type="number" inputMode="decimal" value={l.mass_kg} onChange={(v) => setLine(l.key, { mass_kg: v })} />
              <Choice label="Made in" value={l.origin} onChange={(v) => setLine(l.key, { origin: v })} options={opts(o.bom.origins, { domestic: 'India', imported: 'Imported', unknown: 'Not known' })} />
              {l.component === 'battery-pack' && <Text label="Battery id" value={l.battery_id} onChange={(v) => setLine(l.key, { battery_id: v })} hint="As on the draft Battery Pack Aadhaar." />}
              <Text label="Page" value={l.page} onChange={(v) => setLine(l.key, { page: v })} />
              <Text label="Quoted words (optional)" value={l.quoted_span} onChange={(v) => setLine(l.key, { quoted_span: v })} wide />
            </div>
          )} />
        <div className="db-row-add">
          <button type="button" className="db-btn" onClick={() => set({ lines: [...f.lines, emptyLine()] })}>+ Add a part</button>
          <span className={`db-tally${dev !== null && Math.abs(dev) > tol ? ' off' : ''}`} role="status">
            Parts: {fmtInt(Math.round(total))} kg{kerb ? ` of ${fmtInt(Math.round(kerb))} kg kerb weight (${dev! >= 0 ? '+' : ''}${(100 * dev!).toFixed(1)} %; the check allows ±${Math.round(tol * 100)} %)` : ''}
          </span>
        </div>
      </Section>
    </>
  )
}

// ---------------------------------------------------------------- grid
function Hours({ label, values, onChange, sum }: { label: string; values: string[]; onChange: (v: string[]) => void; sum: string }) {
  return (
    <fieldset className="db-hours">
      <legend>{label} <span className="db-muted">· {sum}</span></legend>
      {values.map((v, h) => (
        <label key={h}><span>{String(h).padStart(2, '0')}:00</span>
          <input className="db-input" type="number" step="any" min="0" inputMode="decimal" value={v} onChange={(e) => onChange(values.map((x, i) => (i === h ? e.target.value : x)))} />
        </label>
      ))}
    </fieldset>
  )
}

export function GridFields({ f, set, o, states }: { f: GridForm; set: (p: Partial<GridForm>) => void; o: Options; states: State[] }) {
  const setRow = (key: number, p: Partial<GridRow>) => set({ rows: f.rows.map((r) => (r.key === key ? { ...r, ...p } : r)) })
  const wSum = f.charging.w.reduce((a, x) => a + (Number(x) || 0), 0)
  const piMean = f.tod.pi.reduce((a, x) => a + (Number(x) || 0), 0) / 24
  return (
    <>
      <Section n={1} title="Where the numbers come from" sub="The source must already be in the database.">
        <Picker table="source" label="Source" value={f.source} onChange={(p) => set({ source: p })} placeholder="Type a title, publisher or id" />
        <Check label="This is made-up test data" hint="(marked as synthetic everywhere)" checked={f.is_synthetic} onChange={(v) => set({ is_synthetic: v })} />
      </Section>

      <Section n={2} title="State and year factors" sub="kg CO₂e per kWh. A state, year and scenario that the grid layer already has cannot be added again.">
        <Rows rows={f.rows} onRemove={(k) => set({ rows: f.rows.filter((r) => r.key !== k) })} title={(i) => `Row ${i + 1}`}
          render={(r) => (
            <div className="db-form-grid">
              <Choice label="State" value={r.state_code} onChange={(v) => setRow(r.key, { state_code: v })} options={states.map((s) => ({ value: s.code, label: s.name }))} />
              <Text label="Year" type="number" inputMode="numeric" value={r.year} onChange={(v) => setRow(r.key, { year: v })} hint={`${o.grid.year_min} to ${o.grid.year_max}`} />
              <Choice label="Scenario" value={r.scenario} onChange={(v) => setRow(r.key, { scenario: v })} options={opts(o.grid.scenarios, Object.fromEntries(o.grid.scenarios.map((s) => [s, cap(s)])))} />
              <Text label="Per kWh generated in the state" type="number" inputMode="decimal" value={r.ef_production} onChange={(v) => setRow(r.key, { ef_production: v })} />
              <Text label="Per kWh used in the state" type="number" inputMode="decimal" value={r.ef_consumption} onChange={(v) => setRow(r.key, { ef_consumption: v })} hint="Includes electricity bought from other states." />
              <Text label="Lost in transmission (share)" type="number" inputMode="decimal" value={r.td_loss} onChange={(v) => setRow(r.key, { td_loss: v })} hint="0.15 means 15 %." />
            </div>
          )} />
        <div className="db-row-add"><button type="button" className="db-btn" onClick={() => set({ rows: [...f.rows, emptyRow()] })}>+ Add a row</button></div>
      </Section>

      <Section n={3} title="Hourly profiles (optional)">
        <Check label="Add a charging profile: the share of charging in each hour" checked={f.charging.on} onChange={(v) => set({ charging: { ...f.charging, on: v } })} />
        {f.charging.on && (
          <>
            <Choice label="Profile" value={f.charging.profile} onChange={(v) => set({ charging: { ...f.charging, profile: v } })} options={opts(o.grid.charging_profiles, PROFILE)}
              hint="A released profile replaces the built-in one of the same name." />
            <Hours label="Share of the day's charging" values={f.charging.w} onChange={(w) => set({ charging: { ...f.charging, w } })} sum={`adds up to ${wSum.toFixed(3)} (must be 1)`} />
          </>
        )}
        <Check label="Add a time-of-day profile: how each hour compares with the year's average" checked={f.tod.on} onChange={(v) => set({ tod: { ...f.tod, on: v } })} />
        {f.tod.on && (
          <>
            <Text label="Year of the profile" type="number" inputMode="numeric" value={f.tod.year} onChange={(v) => set({ tod: { ...f.tod, year: v } })} />
            <Hours label="Multiplier for each hour" values={f.tod.pi} onChange={(pi) => set({ tod: { ...f.tod, pi } })} sum={`average ${piMean.toFixed(3)}`} />
          </>
        )}
      </Section>
    </>
  )
}
