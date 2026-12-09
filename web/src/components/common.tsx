import { useEffect, useState } from 'react'
import { api, type DQBadge, type Schemas } from '../api/client'

// Colour follows the powertrain, never its rank (fixed categorical slots 1-4).
export const PT_SLOT: Record<string, string> = {
  'petrol-E20': '--series-1',
  CNG: '--series-2',
  'strong-hybrid': '--series-3',
  BEV: '--series-4',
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
  supply_chain_io: 'Supply chain (input-output, N5)',
  assembly: 'Assembly (OEM plant)',
  distribution: 'Distribution',
  use_energy: 'Use: fuel / electricity',
  maintenance: 'Maintenance',
  end_of_life: 'End of life',
}

export function cssVar(name: string, el: Element = document.querySelector('.viz-root') ?? document.body): string {
  return getComputedStyle(el).getPropertyValue(name).trim()
}

/** Re-render charts when the OS colour scheme flips (dark steps are selected, not auto-inverted). */
export function useScheme(): string {
  const q = window.matchMedia('(prefers-color-scheme: dark)')
  const [s, setS] = useState(q.matches ? 'dark' : 'light')
  useEffect(() => {
    const f = (e: MediaQueryListEvent) => setS(e.matches ? 'dark' : 'light')
    q.addEventListener('change', f)
    return () => q.removeEventListener('change', f)
  }, [q])
  return s
}

export function useCatalogue(caseId: 'CS-A' | 'e-3W' = 'CS-A') {
  const [vehicles, setVehicles] = useState<Schemas['VehicleSummary'][]>([])
  const [states, setStates] = useState<Schemas['State'][]>([])
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    Promise.all([api.vehicles(caseId), api.states()])
      .then(([v, s]) => { setVehicles(v); setStates(s) })
      .catch((e: Error) => setErr(e.message))
  }, [caseId])
  return { vehicles, states, err }
}

export function DQ({ dq }: { dq?: DQBadge | null }) {
  if (!dq) return <span className="dq">data quality: not scored yet</span>
  return (
    <span className="dq" title="Contribution-weighted pedigree (1 best, 5 worst); share of the result from international proxies">
      <span>pedigree {dq.mean_dqi.toFixed(1)} / 5</span>
      <span className={dq.proxy_share > 0.5 ? 'warn' : ''}>proxy share {(dq.proxy_share * 100).toFixed(0)}%</span>
      {dq.gapfill_max ? <span>max gap-fill level {dq.gapfill_max}</span> : null}
      {dq.synthetic ? <span className="warn">synthetic data</span> : null}
    </span>
  )
}

export const fmt = (x: number, d = 0) => x.toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: d })
