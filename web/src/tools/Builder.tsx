/* Build your own vehicle (Assess): change how much of each material a catalogue vehicle is made of, or add a
   material, and see the life-cycle result of that vehicle. The API applies the changes to a copy of the vehicle
   for one calculation (POST /assess bom_overrides; rules and assumptions A-V-14..17 in engine/vehicle.py); nothing
   is stored. The editor stays closed until asked for, so the page loads nothing extra for a visitor who only reads.
   One component is shown at a time, so the list stays short and fits a phone. A mass box left empty is not zero: only a typed 0 removes a material, and an empty box holds Apply back. */
import { useMemo, useState } from 'react'
import { type BomOverride, type Schemas } from '../api/client'
import { Button, Card, DataTable, ErrorNote, Field, Loading, Msg, Select, Stat, TextInput, type Column } from '../components'
import { useLoad } from '../hooks'
import { fmtNum, fmtPct, fmtSig } from '../lib/format'
import { labelOf } from '../lib/labels'
import { calc } from './calc'
import { RefLine } from './parts'

// Component names of the frozen bill-of-materials template (contracts/templates/bom.schema.json).
const COMPONENTS = ['body', 'chassis', 'ice-powertrain', 'e-drive', 'battery-pack', 'tyres', 'electronics', 'wiring',
  'interior', 'glazing', 'fluids', 'other']
const COMPONENT_LABEL: Record<string, string> = {
  'ice-powertrain': 'Engine and transmission', 'e-drive': 'Electric drive', 'battery-pack': 'Traction battery pack',
}
const MAX_SHARE = 0.3 // the API refuses a change of more than 30% of kerb mass

type Row = { component: string; material: string; base: number }
type Draft = { vehicleId: string; text: Record<string, string>; added: Row[] }
const keyOf = (c: string, m: string) => `${c}|${m}`
const signed = (x: number, digits: number) => `${x < 0 ? '−' : '+'}${fmtNum(Math.abs(x), digits)}`
const componentLabel = (c: string) => labelOf(COMPONENT_LABEL, c)

export function Builder({ vehicleId, vehicleName, applied, built, onApply }: {
  vehicleId: string
  vehicleName: string
  /** the changes the result on the page was calculated with */
  applied: BomOverride[]
  /** the API's summary of the built vehicle, when the result on the page is one */
  built: Schemas['BuiltVehicle'] | null
  onApply: (overrides: BomOverride[]) => void
}) {
  const [open, setOpen] = useState(false)
  const [stored, setStored] = useState<Draft>({ vehicleId, text: {}, added: [] })
  // typed values belong to one vehicle: another vehicle starts from its own catalogue figures
  const draft = stored.vehicleId === vehicleId ? stored : { vehicleId, text: {}, added: [] }
  const mats = useLoad(open ? 'materials' : null, (signal) => calc.materials({ signal }))
  const car = useLoad(open ? `vehicle:${vehicleId}` : null, (signal) => calc.vehicle(vehicleId, { signal }))
  const veh = car.data?.id === vehicleId ? car.data : null   // never the bill of materials of the vehicle before
  const [newC, setNewC] = useState('body')
  const [newM, setNewM] = useState('')

  const editable = useMemo(() => new Set((mats.data ?? []).map((m) => m.id)), [mats.data])
  // by name; the id is added where two materials share a name
  const nameOf = useMemo(() => {
    const n = new Map<string, number>()
    for (const m of mats.data ?? []) n.set(m.name, (n.get(m.name) ?? 0) + 1)
    const tidy = (m: { id: string; name: string }) => (m.name === m.id ? labelOf({}, m.id) : m.name)
    return new Map((mats.data ?? []).map((m) => [m.id, (n.get(m.name) ?? 0) > 1 ? `${m.name}, ${labelOf({}, m.id).toLowerCase()}` : tidy(m)]))
  }, [mats.data])

  // one row per component and material, which is what one change sets
  const rows = useMemo<Row[]>(() => {
    const agg = new Map<string, Row>()
    for (const b of veh?.bom ?? []) {
      const c = b.component ?? 'other', m = b.material ?? ''
      const r = agg.get(keyOf(c, m)) ?? { component: c, material: m, base: 0 }
      r.base += b.mass_kg ?? 0
      agg.set(keyOf(c, m), r)
    }
    const all = [...agg.values(), ...draft.added.filter((a) => !agg.has(keyOf(a.component, a.material)))]
    return all.sort((a, b) => COMPONENTS.indexOf(a.component) - COMPONENTS.indexOf(b.component) || b.base - a.base)
  }, [veh, draft.added])

  const valueOf = (r: Row) => {
    const t = draft.text[keyOf(r.component, r.material)]
    return t === undefined ? r.base : t.trim() === '' ? Number.NaN : Number(t)
  }
  const good = (x: number) => Number.isFinite(x) && x >= 0
  const edited = rows.filter((r) => editable.has(r.material))
  const invalid = edited.some((r) => !good(valueOf(r)))
  const overrides: BomOverride[] = edited
    .filter((r) => good(valueOf(r)) && Math.abs(valueOf(r) - r.base) > 1e-9)
    .map((r) => ({ component: r.component, material: r.material, mass_kg: valueOf(r) }))
  const change = edited.reduce((s, r) => s + (good(valueOf(r)) ? valueOf(r) - r.base : 0), 0)
  const kerb = veh?.kerb_mass_kg ?? 0
  const tooMuch = kerb > 0 && Math.abs(change) > MAX_SHARE * kerb
  const pending = JSON.stringify(overrides) !== JSON.stringify(applied)
  const touched = applied.length > 0 || overrides.length > 0 || draft.added.length > 0 || Object.keys(draft.text).length > 0

  const setText = (k: string, v: string) => setStored({ ...draft, text: { ...draft.text, [k]: v } })
  const addRow = () => {
    if (!newM || rows.some((r) => r.component === newC && r.material === newM)) return
    setStored({ ...draft, added: [...draft.added, { component: newC, material: newM, base: 0 }], text: { ...draft.text, [keyOf(newC, newM)]: '' } })
    setNewM('')
  }
  const reset = () => { setStored({ vehicleId, text: {}, added: [] }); onApply([]) }
  const choices = (mats.data ?? []).filter((m) => (newC === 'battery-pack' || !m.id.startsWith('cathode-'))
    && !rows.some((r) => r.component === newC && r.material === m.id))

  const shown = rows.filter((r) => r.component === newC)
  const cols: Column<Row>[] = [
    { key: 'm', header: 'Material', rowHeader: true, render: (r) => nameOf.get(r.material) ?? labelOf({}, r.material) },
    { key: 'base', header: 'Now, kg', numeric: true, render: (r) => fmtNum(r.base, 1) },
    { key: 'new', header: 'New, kg', numeric: true, render: (r) => {
      if (!editable.has(r.material)) return <span className="text-muted">Fixed</span>
      const k = keyOf(r.component, r.material)
      return (
        <TextInput type="number" inputMode="decimal" min={0} step="any" width="xs" invalid={!good(valueOf(r))}
          aria-label={`New mass of ${nameOf.get(r.material) ?? r.material} in ${componentLabel(r.component)}, kg`}
          value={draft.text[k] ?? String(Math.round(r.base * 10) / 10)} onChange={(v) => setText(k, v)} />
      )
    } },
  ]

  return (
    <Card title="Build your own vehicle"
      intro={`Change how much of each material ${vehicleName || 'this vehicle'} is made of and see the result change. Nothing is saved.`}
      actions={<Button size="sm" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? 'Close the materials' : 'Change the materials'}</Button>}>
      {built && (
        <div className="stats">
          <Stat label="Kerb mass" value={built.kerb_mass_kg} unit="kg" note={`${signed(built.mass_change_kg, 1)} kg against the catalogue vehicle`} />
          <Stat label="Energy use in the lab test" value={fmtSig(built.lab_energy, 3)} unit={built.lab_energy_unit}
            note={`${signed((built.lab_energy / built.base_lab_energy - 1) * 100, 1)}% · follows the mass`} />
          <Stat label="Materials changed" value={built.changes.length} />
        </div>
      )}
      {open && (mats.error ? <ErrorNote error={mats.error} onRetry={mats.reload} title="The list of materials could not be loaded." />
        : car.error ? <ErrorNote error={car.error} onRetry={car.reload} title="The materials of this vehicle could not be loaded." />
        : !veh || !mats.data ? <Loading label="Loading the materials" />
        : (
          <div className="stack">
            <Field label="Component" help={`${overrides.length} ${overrides.length === 1 ? 'material' : 'materials'} changed in the whole vehicle.`} quietHelp>
              <Select value={newC} width="md" onChange={(c) => { setNewC(c); setNewM('') }}
                options={COMPONENTS.map((c) => ({ value: c, label: componentLabel(c) }))} />
            </Field>
            <DataTable caption={`Materials in ${componentLabel(newC)} of ${vehicleName || 'this vehicle'}`} plain dense rows={shown} columns={cols}
              rowKey={(r) => keyOf(r.component, r.material)} empty="This vehicle has no material in this component yet. Add one below." />
            <div className="calc-grid">
              <Field label="Material to add" help={newC === 'battery-pack' ? 'A battery has one cathode chemistry: set the old one to 0 to change it.' : undefined}>
                <Select value={newM} onChange={setNewM}
                  options={[{ value: '', label: 'Choose a material' }, ...choices.map((m) => ({ value: m.id, label: nameOf.get(m.id) ?? m.name }))]} />
              </Field>
              <Field label="New row" hideLabel>
                <Button disabled={!newM} onClick={addRow}>Add the material</Button>
              </Field>
            </div>
            <p className="text-muted calc-note" role="status">
              Mass change {signed(change, 1)} kg{kerb ? ` (${fmtPct(Math.abs(change) / kerb)} of ${fmtNum(kerb, 0)} kg kerb mass)` : ''}.
              Each row is the total of one material in one component; 0 removes it. Energy use follows the mass.
            </p>
            {invalid && <Msg bad="Enter a mass of 0 kg or more in every row. An empty box is not zero." />}
            {tooMuch && <Msg bad={`The mass can change by at most ${MAX_SHARE * 100}% of the kerb mass.`} />}
            <div className="cluster">
              <Button variant="primary" disabled={invalid || tooMuch || !pending} onClick={() => onApply(overrides)}>Apply the changes</Button>
              <Button disabled={!touched} onClick={reset}>Back to the catalogue vehicle</Button>
            </div>
          </div>
        ))}
      <RefLine>assumptions A-V-14 to A-V-17 · GREET 2025 mass elasticity</RefLine>
    </Card>
  )
}
