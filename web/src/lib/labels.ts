// Names shown for the codes the engine uses (powertrains, life-cycle stages), and the fixed chart colour of each
// powertrain. One table, so a chart legend, a table header and a sentence never disagree.

/** Chart colour slot of each powertrain: colour follows the powertrain, never its rank. */
export const PT_SLOT: Record<string, 1 | 2 | 3 | 4> = {
  'petrol-E20': 1,
  CNG: 2,
  'strong-hybrid': 3,
  BEV: 4,
}

export const PT_LABEL: Record<string, string> = {
  'petrol-E20': 'Petrol E20',
  CNG: 'CNG',
  'strong-hybrid': 'Strong hybrid',
  BEV: 'BEV',
}

export const STAGE_LABEL: Record<string, string> = {
  materials: 'Materials',
  components_battery: 'Traction battery',
  supply_chain_io: 'Supply chain (input–output)',
  assembly: 'Assembly',
  distribution: 'Distribution',
  use_energy: 'Fuel and electricity in use',
  maintenance: 'Maintenance',
  end_of_life: 'End of life',
}

/** The label of a code, or the code itself tidied up ("some_code" -> "Some code") when it is not in the table. */
export function labelOf(table: Record<string, string>, code: string | null | undefined): string {
  if (!code) return '–'
  if (table[code]) return table[code]
  const words = code.replace(/[_-]+/g, ' ').trim()
  return words.charAt(0).toUpperCase() + words.slice(1)
}
