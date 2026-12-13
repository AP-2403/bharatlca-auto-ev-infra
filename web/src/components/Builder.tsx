import { useEffect, useMemo, useState } from 'react'
import { api, type BomOverride, type Schemas } from '../api/client'
import { fmt } from './common'

// Component names of the frozen BOM template (contracts/templates/bom.schema.json).
const COMPONENTS = ['body', 'chassis', 'ice-powertrain', 'e-drive', 'battery-pack', 'tyres', 'electronics', 'wiring',
  'interior', 'glazing', 'fluids', 'other'] as const
const MAX_SHARE = 0.3 // A-V-16: at most +/-30 % of kerb mass

type Row = { component: string; material: string; base: number }
const key = (c: string, m: string) => `${c}|${m}`

/** Build-your-own vehicle (Assess view): edit the masses of a catalogue car's bill of materials or add materials.
 *  The API applies the overrides to a copy of the car (A-V-14..17); nothing is stored. */
export default function Builder({ vehicleId, applied, built, onApply }: {
  vehicleId: string
  applied: BomOverride[]
  built?: Schemas['BuiltVehicle'] | null
  onApply: (o: BomOverride[]) => void
}) {
  const [veh, setVeh] = useState<Schemas['Vehicle'] | null>(null)
  const [mats, setMats] = useState<Schemas['Material'][] | null>(null)
  const [loadErr, setLoadErr] = useState<string | null>(null)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [added, setAdded] = useState<Row[]>([])
  const [newC, setNewC] = useState<string>('body')
  const [newM, setNewM] = useState<string>('')

  useEffect(() => {
    api.materials().then(setMats).catch((e: Error) => setLoadErr(`Could not load the material list: ${e.message}`))
  }, [])
  useEffect(() => {
    let current = true // ignore a slower response for a car that is no longer selected
    setVeh(null); setDraft({}); setAdded([]); setLoadErr((e) => (e?.startsWith('Could not load the car') ? null : e))
    api.vehicle(vehicleId)
      .then((v) => { if (current) setVeh(v) })
      .catch((e: Error) => { if (current) setLoadErr(`Could not load the car's bill of materials: ${e.message}`) })
    return () => { current = false }
  }, [vehicleId])

  const editable = useMemo(() => new Set((mats ?? []).map((m) => m.id)), [mats])
  // label by name; add the id where two materials share a name (e.g. wrought and cast aluminium)
  const name = useMemo(() => {
    const n = new Map<string, number>()
    for (const m of mats ?? []) n.set(m.name, (n.get(m.name) ?? 0) + 1)
    return Object.fromEntries((mats ?? []).map((m) => [m.id, (n.get(m.name) ?? 0) > 1 ? `${m.name} (${m.id})` : m.name]))
  }, [mats])

  // one row per component and material, as the API overrides them (A-V-14)
  const rows: Row[] = useMemo(() => {
    const agg = new Map<string, Row>()
    for (const b of veh?.bom ?? []) {
      const c = b.component ?? 'other', m = b.material ?? ''
      const r = agg.get(key(c, m)) ?? { component: c, material: m, base: 0 }
      r.base += b.mass_kg ?? 0
      agg.set(key(c, m), r)
    }
    const out = [...agg.values(), ...added.filter((a) => !agg.has(key(a.component, a.material)))]
    return out.sort((a, b) => COMPONENTS.indexOf(a.component as never) - COMPONENTS.indexOf(b.component as never) || b.base - a.base)
  }, [veh, added])

  // an empty or unfinished field is not 0: only a typed 0 removes a material
  const value = (r: Row) => {
    const d = draft[key(r.component, r.material)]
    return d === undefined ? r.base : d.trim() === '' ? NaN : Number(d)
  }
  const invalid = rows.some((r) => editable.has(r.material) && !(value(r) >= 0 && Number.isFinite(value(r))))
  const overrides: BomOverride[] = rows
    .filter((r) => editable.has(r.material) && Math.abs(value(r) - r.base) > 1e-9)
    .map((r) => ({ component: r.component, material: r.material, mass_kg: value(r) }))
  const dm = overrides.reduce((s, o) => s + o.mass_kg, 0) - overrides.reduce((s, o) =>
    s + (rows.find((r) => r.component === o.component && r.material === o.material)?.base ?? 0), 0)
  const kerb = veh?.kerb_mass_kg ?? 0
  const tooMuch = kerb > 0 && Math.abs(dm) > MAX_SHARE * kerb
  const pending = JSON.stringify(overrides) !== JSON.stringify(applied)

  const addRow = () => {
    if (!newM || rows.some((r) => r.component === newC && r.material === newM)) return
    setAdded((a) => [...a, { component: newC, material: newM, base: 0 }])
    setDraft((d) => ({ ...d, [key(newC, newM)]: '' }))
  }
  const reset = () => { setDraft({}); setAdded([]); onApply([]) }

  return (
    <details className="card" open={applied.length > 0}>
      <summary><strong>Build your own</strong> <span className="muted">· change the bill of materials of this car</span></summary>
      <p className="sub">Each row is the total mass of one material in one component. Kerb mass follows the change and energy use
        scales with it (GREET 2025 mass elasticity), at most ±{MAX_SHARE * 100}% of kerb mass · assumptions A-V-14..17 ·
        the result is computed, not stored</p>
      {built && (
        <p>Built from <strong>{veh?.name ?? built.base_vehicle_id}</strong>: kerb mass {fmt(built.kerb_mass_kg)} kg
          ({built.mass_change_kg >= 0 ? '+' : ''}{fmt(built.mass_change_kg, 1)} kg) · lab energy{' '}
          {built.lab_energy.toPrecision(3)} {built.lab_energy_unit} ({fmt((built.lab_energy / built.base_lab_energy - 1) * 100, 1)}%)</p>
      )}
      {loadErr ? <p className="err">{loadErr}</p> : !veh || !mats ? <p className="muted">Loading…</p> : (
        <>
          <table className="data">
            <thead><tr><th className="txt">Component</th><th className="txt">Material</th><th>Catalogue, kg</th><th>New, kg</th></tr></thead>
            <tbody>{rows.map((r) => {
              const k = key(r.component, r.material)
              const ok = editable.has(r.material)
              return (
                <tr key={k}>
                  <td className="txt">{r.component}</td>
                  <td className="txt">{name[r.material] ?? r.material}{ok ? '' : ' (cut off, fixed)'}</td>
                  <td>{fmt(r.base, 1)}</td>
                  <td>{ok
                    ? <input type="number" min={0} step="any" style={{ width: '7rem' }} aria-label={`${r.component} ${r.material} kg`}
                        value={draft[k] ?? String(Math.round(r.base * 10) / 10)}
                        onChange={(e) => setDraft((d) => ({ ...d, [k]: e.target.value }))} />
                    : '–'}</td>
                </tr>
              )
            })}</tbody>
          </table>
          <div className="filters">
            <label>Add to
              <select value={newC} onChange={(e) => { setNewC(e.target.value); if (e.target.value !== 'battery-pack' && newM.startsWith('cathode-')) setNewM('') }}>
                {COMPONENTS.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
            <label>Material
              <select value={newM} onChange={(e) => setNewM(e.target.value)}>
                <option value="">choose…</option>
                {mats.filter((m) => newC === 'battery-pack' || !m.id.startsWith('cathode-')).map((m) => <option key={m.id} value={m.id}>{name[m.id]}{m.in_bom ? '' : ' (not in a catalogue car)'}</option>)}
              </select>
            </label>
            <button className="reset" disabled={!newM} onClick={addRow}>Add row</button>
          </div>
          <p className={tooMuch ? 'err' : 'muted'}>
            Mass change {dm >= 0 ? '+' : ''}{fmt(dm, 1)} kg{kerb ? ` (${fmt((dm / kerb) * 100, 1)}% of ${fmt(kerb)} kg)` : ''}
            {tooMuch ? ` · more than ±${MAX_SHARE * 100}% is not allowed` : ''}
          </p>
          {invalid && <p className="err">Enter a mass of 0 or more in every row (0 removes the material).</p>}
          <button className="reset" disabled={invalid || tooMuch || !pending} onClick={() => onApply(overrides)}>Apply</button>{' '}
          <button className="reset" disabled={applied.length === 0 && overrides.length === 0 && added.length === 0} onClick={reset}>Reset to catalogue car</button>
        </>
      )}
    </details>
  )
}
