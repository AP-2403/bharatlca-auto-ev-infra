// The vehicles and states every Calculator page picks from, loaded once per case study and cancelled with the page.
import type { Schemas } from '../api/client'
import { useLoad } from '../hooks'
import { labelOf, PT_LABEL } from '../lib/labels'
import { calc, type CaseId } from './calc'

export type Catalogue = { vehicles: Schemas['VehicleSummary'][]; states: Schemas['State'][] }

export function useCatalogue(caseId: CaseId = 'CS-A') {
  return useLoad<Catalogue>(`catalogue:${caseId}`, async (signal) => {
    const [vehicles, states] = await Promise.all([calc.vehicles(caseId, { signal }), calc.states({ signal })])
    return { vehicles, states }
  })
}

/** "Tata Tigor EV (BEV)": the vehicle and its powertrain, for a picker. */
export const vehicleLabel = (v: Schemas['VehicleSummary']) => `${v.name} (${labelOf(PT_LABEL, v.powertrain)})`

/** A short name for a legend: the name without a trailing "(2024)". */
export const shortName = (name: string) => name.replace(/\s*\(\d{4}\)\s*$/, '')
