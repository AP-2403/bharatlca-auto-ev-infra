// @vitest-environment jsdom
// The Calculator's pages, through the whole app (sign-in, frame, routes) with the API stood in: each page opens with
// its one heading and tab title; a slow calculation says so and can be cancelled; a newer choice cancels the older
// request; a failed or refused request is said in plain words with "Try again" and never looks like an empty list;
// codes for reviewers (brief sections, N-numbers, assumption ids) appear only in the quiet reference lines.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { type Routes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'

// ECharts needs a real canvas; the charts are stood in by a box that keeps the options it was given
const charts: unknown[] = []
vi.mock('echarts-for-react', () => ({ default: (p: { option: unknown }) => { charts.push(p.option); return <div data-testid="chart" /> } }))
vi.mock('echarts', () => ({ registerMap: () => {} }))

beforeEach(() => {
  charts.length = 0
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} }))
})

const VEHICLES = [
  { id: 'compact-tigor-bev', name: 'Tata Tigor EV (2024)', powertrain: 'BEV' },
  { id: 'compact-dzire-petrol', name: 'Maruti Dzire petrol (2024)', powertrain: 'petrol-E20' },
  { id: 'compact-dzire-cng', name: 'Maruti Dzire CNG (2024)', powertrain: 'CNG' },
]
const STATES = [{ code: 'IN-MH', name: 'Maharashtra' }, { code: 'IN-KA', name: 'Karnataka' }]
const dist = (median: number, extra: object = {}) => ({ median, mean: median, p5: median * 0.9, p95: median * 1.1, unit: 'kg CO2e/km', n: 1000, ...extra })
const DQ = { mean_dqi: 2.3, proxy_share: 0.51, gapfill_max: 4, synthetic: false }
const ASSESS = {
  vehicle_id: 'compact-tigor-bev', indicator: 'gwp100',
  scenario: { state: 'IN-MH', purchase_year: 2026, lifetime_km: 150000, lifetime_years: 15 },
  total: dist(0.12, { dq: DQ }),
  ghg_split: { fossil: dist(0.11), biogenic: dist(0.001), luc: dist(0.0005) },
  stages: [{ stage: 'materials', value: dist(0.03) }, { stage: 'use_energy', value: dist(0.07) }],
  other_indicators: [
    { indicator: 'pm', name: 'Particulate matter', unit: 'disease incidence', method: 'EF 3.1', total: 2.95e-8, stages: [{ stage: 'materials', value: 1e-8 }] },
    { indicator: 'inventory', name: 'Inventory', unit: '', method: '', stages: [], inventory: { nox_kg: 0.0004, sox_kg: 0.0002, pm25_kg: 0.00001, nh3_kg: 0.000001, water_m3: 0.002 } },
  ],
  sankey: { links: [{ source: 'steel-crude-bf-bof-in-2023', target: 'production', value: 0.01 }] },
}

function open(at: string, routes: Routes, user: unknown = USERS.guest) {
  window.history.replaceState(null, '', at)
  const f = mockApi({
    'GET /auth/me': { user }, 'GET /auth/config': CONFIG, 'GET /site/banner': { on: false, text: '', tone: 'info' },
    'GET /quality/summary': { n_processes: 49, n_exchanges: 1300, synthetic_count: 3, dqi_histogram: { 1: 10, 2: 20, 3: 5, 4: 1, 5: 0 }, by_tier: { 1: 12, 3: 4 }, by_gapfill_level: { 4: 7 } },
    'GET /vehicles': VEHICLES, 'GET /states': STATES,
    'GET /provenance/processes': [{ id: 'steel-crude-bf-bof-in-2023', name: 'Crude steel, blast furnace route (India, 2023)', n_exchanges: 4, dqi_mean: 2.1, gapfill_level: 1 }],
    ...routes,
  })
  render(<App />)
  return f
}

/** All text a person reads, without the reference lines (where codes are allowed). */
function visibleText(): string {
  const main = screen.getByRole('main').cloneNode(true) as HTMLElement
  main.querySelectorAll('.ref-line, .sr-only, pre').forEach((n) => n.remove())
  return main.textContent ?? ''
}
const CODES = /PDF §|brief §|\bN[1-9]\b|\bCS-[ABC]\b|\bA-[A-Z0-9]+-\d|Eq\. ?\d/

describe('Assess', () => {
  it('shows the result with plain words, named processes and no codes, and names the tab', async () => {
    open('/tools', { 'POST /assess': ASSESS, 'GET /vehicles/compact-tigor-bev/components': [
      { component: 'battery-pack', mass_kg: 210, kg_co2e: 3100, kg_co2e_per_kg: 14.8, indian_data_share: 0.2, dq: DQ },
    ] })
    expect(await screen.findByRole('heading', { name: 'Assess', level: 1 })).toBeTruthy()
    expect(await screen.findByRole('heading', { name: 'Life-cycle greenhouse gases' })).toBeTruthy()
    await waitFor(() => expect(document.title).toBe('Assess · BharatLCA'))
    expect(await screen.findByText(/Data quality 2.3 of 5 · 51% stand-in data/)).toBeTruthy()
    // the hotspot is named from the catalogue, not shown as its id
    expect(await screen.findByText('Crude steel, blast furnace route (India, 2023)')).toBeTruthy()
    // tiny impacts in a readable power of ten, never exponent notation
    expect(screen.getByText('10⁻⁹ disease incidence')).toBeTruthy()
    expect(visibleText()).not.toMatch(/e-\d/)
    expect(await screen.findByText('Traction battery (pack and cells)')).toBeTruthy()
    expect(visibleText()).not.toMatch(CODES)
    expect(screen.getAllByText(/^Reference:/).length).toBeGreaterThan(0)
  })

  it('a slow calculation says so, can be cancelled, and can be asked again', async () => {
    const f = open('/tools', { 'POST /assess': { pending: true }, 'GET /vehicles/compact-tigor-bev/components': [] })
    expect(await screen.findByText(/This can take up to a minute/)).toBeTruthy()
    await waitFor(() => expect(callsTo(f, 'POST /assess')).toHaveLength(1))   // the note can show before the request leaves
    const signal = callsTo(f, 'POST /assess')[0].init?.signal as AbortSignal
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(await screen.findByText(/Calculation stopped/)).toBeTruthy()
    expect(signal.aborted).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Calculate again' }))
    await waitFor(() => expect(callsTo(f, 'POST /assess')).toHaveLength(2))
  })

  it('a newer choice cancels the older calculation, so a late answer cannot overwrite it', async () => {
    const f = open('/tools', { 'POST /assess': { pending: true }, 'GET /vehicles/compact-dzire-petrol/components': [], 'GET /vehicles/compact-tigor-bev/components': [] })
    const vehicle = await screen.findByLabelText('Vehicle')
    await waitFor(() => expect(callsTo(f, 'POST /assess').length).toBeGreaterThan(0))
    const first = callsTo(f, 'POST /assess').at(-1)!.init?.signal as AbortSignal
    fireEvent.change(vehicle, { target: { value: 'compact-dzire-petrol' } })
    await waitFor(() => expect(callsTo(f, 'POST /assess').at(-1)!.body.vehicle_id).toBe('compact-dzire-petrol'))
    expect(first.aborted).toBe(true)
    // charging is a BEV setting: hidden for a petrol car and not sent
    expect(screen.queryByLabelText('Charging')).toBeNull()
    expect(callsTo(f, 'POST /assess').at(-1)!.body.scenario.charging_profile).toBeUndefined()
  })

  it('a busy engine is said in plain words with "Try again", not as raw red text', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      open('/tools', { 'POST /assess': { status: 429, body: { detail: 'Too many requests to calculations (assess): at most 30 a minute from one address. Please wait 17 s and try again.', code: 'too_many_requests', retry_after: 90 } },
        'GET /vehicles/compact-tigor-bev/components': [] })
      expect(await screen.findByText('The calculator is busy.')).toBeTruthy()
      expect(screen.getByText(/Try again in 90 seconds/)).toBeTruthy()
      expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy()
    } finally { vi.useRealTimers() }
  })

  it('waits as the engine asks and tries once more on a short "too many requests"', async () => {
    let n = 0
    const f = open('/tools', {
      'POST /assess': () => (++n === 1 ? { status: 429, body: { detail: 'Busy.', code: 'too_many_requests', retry_after: 1 } } : ASSESS),
      'GET /vehicles/compact-tigor-bev/components': [],
    })
    expect(await screen.findByRole('heading', { name: 'Life-cycle greenhouse gases' }, { timeout: 3000 })).toBeTruthy()
    expect(callsTo(f, 'POST /assess')).toHaveLength(2)
  })

  it('build your own vehicle: loads only when asked, sends the changes, and an empty box is not zero', async () => {
    const BUILT = { base_vehicle_id: 'compact-tigor-bev', base_kerb_mass_kg: 1235, kerb_mass_kg: 1159, mass_change_kg: -76,
      base_lab_energy: 0.108, lab_energy: 0.104, lab_energy_unit: 'kWh/km', changes: [{ component: 'body', material: 'steel', base_mass_kg: 326, mass_kg: 250 }] }
    const f = open('/tools', {
      'POST /assess': (init: RequestInit | undefined) => (JSON.parse(String(init?.body)).bom_overrides ? { ...ASSESS, built_vehicle: BUILT } : ASSESS),
      'GET /vehicles/compact-tigor-bev/components': [],
      'GET /materials': [{ id: 'steel', name: 'Steel', in_bom: true }, { id: 'cathode-lfp', name: 'LFP cathode', in_bom: true }, { id: 'gfrp', name: 'Glass-fibre plastic', in_bom: false }],
      'GET /vehicles/compact-tigor-bev': { id: 'compact-tigor-bev', name: 'Tata Tigor EV (2024)', kerb_mass_kg: 1235, bom: [
        { component: 'body', material: 'steel', mass_kg: 300 }, { component: 'body', material: 'steel', mass_kg: 26 },
        { component: 'battery-pack', material: 'cathode-lfp', mass_kg: 60 }, { component: 'other', material: 'other', mass_kg: 100 }] },
    })
    expect(await screen.findByRole('heading', { name: 'Build your own vehicle' })).toBeTruthy()
    expect(callsTo(f, 'GET /materials')).toHaveLength(0)                       // nothing extra until the editor is opened
    fireEvent.click(screen.getByRole('button', { name: 'Change the materials' }))
    const steel = await screen.findByLabelText('New mass of Steel in Body, kg') as HTMLInputElement
    expect(steel.value).toBe('326')                                            // the two body-steel lines as one row
    const apply = screen.getByRole('button', { name: 'Apply the changes' }) as HTMLButtonElement
    expect(apply.disabled).toBe(true)
    fireEvent.change(steel, { target: { value: '' } })
    expect(await screen.findByText(/An empty box is not zero/)).toBeTruthy()
    expect(apply.disabled).toBe(true)
    fireEvent.change(steel, { target: { value: '1000' } })                     // +674 kg on a 1,235 kg vehicle
    expect(await screen.findByText(/at most 30% of the kerb mass/)).toBeTruthy()
    expect(apply.disabled).toBe(true)
    // cathode materials are offered for the battery pack only
    const material = screen.getByLabelText('Material to add') as HTMLSelectElement
    expect([...material.options].map((o) => o.value)).toEqual(['', 'gfrp'])
    fireEvent.change(steel, { target: { value: '250' } })
    fireEvent.change(screen.getByLabelText('Component'), { target: { value: 'other' } })
    expect(await screen.findByText('Fixed')).toBeTruthy()                      // the cut-off line cannot be edited
    await waitFor(() => expect(apply.disabled).toBe(false))
    fireEvent.click(apply)
    await waitFor(() => expect(callsTo(f, 'POST /assess').at(-1)!.body.bom_overrides).toEqual([{ component: 'body', material: 'steel', mass_kg: 250 }]))
    expect(await screen.findByRole('heading', { name: 'Life-cycle greenhouse gases of your vehicle' })).toBeTruthy()
    expect(await screen.findByText('−76.0 kg against the catalogue vehicle')).toBeTruthy()
    expect(visibleText()).not.toMatch(CODES)
    // back to the catalogue vehicle: the next calculation carries no changes
    fireEvent.click(screen.getByRole('button', { name: 'Back to the catalogue vehicle' }))
    await waitFor(() => expect(callsTo(f, 'POST /assess').at(-1)!.body.bom_overrides).toBeUndefined())
  })

  it('build your own vehicle says which list failed to load', async () => {
    open('/tools', { 'POST /assess': ASSESS, 'GET /vehicles/compact-tigor-bev/components': [],
      'GET /materials': { status: 500, body: { detail: 'x' } }, 'GET /vehicles/compact-tigor-bev': { id: 'compact-tigor-bev', kerb_mass_kg: 1235, bom: [] } })
    fireEvent.click(await screen.findByRole('button', { name: 'Change the materials' }))
    expect(await screen.findByText('The list of materials could not be loaded.')).toBeTruthy()
  })
})

describe('Compare', () => {
  const CURVE = (label: string, g: string) => ({ label, grid_scenario: g, km: [0, 150000], median: [5000, 20000], p5: [4500, 18000], p95: [5500, 22000] })
  const RESULT = (label: string, g: string, lifetime_km: number) => ({ label, grid_scenario: g, result: { ...ASSESS, scenario: { ...ASSESS.scenario, lifetime_km } } })
  const COMPARE = {
    results: ['slow', 'planned', 'accelerated'].flatMap((g) => VEHICLES.map((v) => RESULT(v.name, g, 280000))),
    pairwise: VEHICLES.slice(1).map((v) => ({ a: VEHICLES[0].name, b: v.name, grid_scenario: 'planned', p_a_lower: 0.97, breakeven_km: { median: 42000, p5: 30000, p95: 60000 } })),
    cumulative_curves: ['slow', 'planned', 'accelerated'].flatMap((g) => VEHICLES.map((v) => CURVE(v.name, g))),
  }
  const INSIGHTS = Array.from({ length: 6 }, (_, i) => ({ rule_id: `R${i}`, text: `Sentence number ${i + 1}.`, inputs: { x: i } }))

  it('an old address keeps its query: /compare?case=e-3W opens the three-wheeler case under /tools', async () => {
    open('/compare?case=e-3W', { 'POST /compare': COMPARE, 'POST /insights': INSIGHTS })
    await waitFor(() => expect(window.location.pathname + window.location.search).toBe('/tools/compare?case=e-3W'))
  })

  it('puts the chart first, the chances as figures, and three sentences behind a click', async () => {
    open('/tools/compare', { 'POST /compare': COMPARE, 'POST /insights': INSIGHTS })
    expect(await screen.findByRole('heading', { name: "Cumulative emissions over the vehicle's life" })).toBeTruthy()
    expect(screen.getAllByText('97%').length).toBeGreaterThan(0)
    expect(await screen.findByText('Sentence number 3.')).toBeTruthy()
    expect(screen.queryByText('Sentence number 4.')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Show all 6' }))
    expect(screen.getByText('Sentence number 6.')).toBeTruthy()
    // whole-life tonnes use the vehicle's own lifetime (2,80,000 km here), not a fixed 1,50,000
    const table = screen.getByRole('table', { name: /Results on the planned grid/ })
    expect(within(table).getAllByText('33.6').length).toBeGreaterThan(0)
    expect(visibleText()).not.toMatch(CODES)
  })

  it('a failed sentence request is an error with Try again, not an empty card', async () => {
    open('/tools/compare', { 'POST /compare': COMPARE, 'POST /insights': { status: 500, body: { detail: 'boom', code: 'internal' } } })
    expect(await screen.findByText('The sentences could not be written.')).toBeTruthy()
  })
})

describe('Battery', () => {
  const caseOf = (chemistry: string, cell_origin: string, eol: string, m: number) => ({ chemistry, cell_origin, eol, total: dist(m), production: dist(m), by_group: { cathode: m / 2 }, eol_terms: { net: -2 } })
  const RES = (eols: string[]) => ({
    unit: 'kg CO2e/kWh', pack_kg_per_kwh: { LFP: 7.1, NMC811: 5.9 },
    cases: eols.flatMap((e) => [caseOf('LFP', 'imported_cells', e, 70), caseOf('NMC811', 'imported_cells', e, 90)]),
    p_lfp_lower: eols.map((e) => ({ cell_origin: 'imported_cells', eol: e, p: 0.995 })),
  })

  it('is called "Battery pack", keeps the headline, and offers the end of life only with the formula', async () => {
    const f = open('/tools/battery', { 'POST /battery': (init?: RequestInit) => RES(JSON.parse(String(init?.body)).eol_options) })
    expect(await screen.findByRole('heading', { name: 'Battery pack', level: 1 })).toBeTruthy()
    expect((await screen.findAllByText('More than 99%')).length).toBeGreaterThan(0)
    expect(screen.queryByLabelText('End of life')).toBeNull()
    expect((screen.getByLabelText(/Second-life displacement/) as HTMLInputElement).disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('End-of-life method'), { target: { value: 'cff' } })
    expect((await screen.findByLabelText('End of life') as HTMLSelectElement).value).toBe('second_life')
    await waitFor(() => expect(callsTo(f, 'POST /battery').at(-1)!.body.eol_mode).toBe('cff'))
    expect(visibleText()).not.toMatch(CODES)
  })
})

describe('Scenarios', () => {
  it('groups the settings, hides the ones for other powertrains, and resets only when something changed', async () => {
    open('/tools/scenarios', { 'POST /assess': ASSESS })
    expect(await screen.findByRole('heading', { name: 'Scenarios', level: 1 })).toBeTruthy()
    expect(screen.getByRole('group', { name: 'Electricity' })).toBeTruthy()
    expect(screen.getByLabelText('Battery cells')).toBeTruthy()            // a BEV
    expect(screen.queryByLabelText('Gas source')).toBeNull()
    expect((screen.getByRole('button', { name: 'Reset to defaults' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.change(await screen.findByLabelText('Vehicle'), { target: { value: 'compact-dzire-cng' } })
    expect(await screen.findByLabelText('Gas source')).toBeTruthy()
    expect(screen.queryByLabelText('Battery cells')).toBeNull()
    fireEvent.change(screen.getByLabelText('End of life'), { target: { value: 'cff' } })
    expect((screen.getByRole('button', { name: 'Reset to defaults' }) as HTMLButtonElement).disabled).toBe(false)
    expect(await screen.findByRole('heading', { name: 'This scenario' })).toBeTruthy()
    expect(await screen.findByText(/changed from the defaults: end of life/)).toBeTruthy()
  })

  it('sends the many small calculations a few at a time and remembers them', async () => {
    const f = open('/tools/scenarios', { 'POST /assess': ASSESS })
    let inFlight = 0, most = 0
    const inner = globalThis.fetch
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
      if (!String(input).endsWith('/assess')) return inner(input, init)
      inFlight++; most = Math.max(most, inFlight)
      await new Promise((r) => setTimeout(r, 5))
      inFlight--
      return inner(input, init)
    })
    await waitFor(() => expect(screen.getAllByTestId('chart').length).toBeGreaterThanOrEqual(2), { timeout: 8000 })
    expect(most).toBeLessThanOrEqual(5)       // three small ones at a time, the headline and the defaults
    // 21 for the trajectory, one per lever (the base comes from the trajectory), the headline and the defaults
    expect(callsTo(f, 'POST /assess').length).toBeLessThan(45)
  }, 15000)

  it('a vehicle change runs nothing more for the old vehicle while the controls settle', async () => {
    const f = open('/tools/scenarios', { 'POST /assess': ASSESS })
    // the sensitivity chart is there: the trajectory has finished, so a new lever key would run at once
    await waitFor(() => expect(screen.getAllByText('Change from each setting').length).toBeGreaterThan(0), { timeout: 8000 })
    const forVehicle = (id: string) => callsTo(f, 'POST /assess').filter((c) => c.body.vehicle_id === id).length
    const before = forVehicle('compact-tigor-bev')
    fireEvent.change(screen.getByLabelText('Vehicle'), { target: { value: 'compact-dzire-cng' } })
    await waitFor(() => expect(forVehicle('compact-dzire-cng')).toBeGreaterThan(0), { timeout: 3000 })
    expect(forVehicle('compact-tigor-bev')).toBe(before)
  }, 15000)
})

describe('Data quality', () => {
  it('names the data gaps in words and offers the list as a file', async () => {
    open('/tools/quality', { 'GET /quality/gaps': [
      { rank: 1, parameter: 'lci:steel-crude-bf-bof-in-2023', sobol_total: 0.2, dqi: 3.1, cost_class: 2, priority: 0.0123, suggested_source: 'JPC annual report' },
      { rank: 2, parameter: 'fuel:cng', sobol_total: 0.1, dqi: 2, cost_class: 1, priority: 0.004 },
    ] })
    expect(await screen.findByRole('heading', { name: 'Data quality', level: 1 })).toBeTruthy()
    expect(await screen.findByText('Crude steel, blast furnace route (India, 2023)')).toBeTruthy()
    expect(screen.getByText('Fuel pathway: CNG')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Download the top 20 (CSV)' }).getAttribute('href')).toContain('/quality/gaps.csv?case_study=CS-A')
    expect(visibleText()).not.toMatch(CODES)
  })
})

describe('Review queue', () => {
  it('a failed load is an error with Try again, never "nothing in the queue"', async () => {
    open('/tools/review', {
      'GET /review/queue': { status: 503, body: { detail: 'The database is resting.', code: 'unavailable' } },
      'GET /review/ready': [], 'GET /review/runs': [],
    }, USERS.admin)
    expect(await screen.findByRole('heading', { name: 'Review queue', level: 1 })).toBeTruthy()
    expect(await screen.findByText('The database is not available right now.')).toBeTruthy()
    expect(screen.queryByText(/Nothing/)).toBeNull()
    // an empty run list says so without a shell command
    expect(await screen.findByText('No runs yet')).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/python -m/)
  })

  it('an empty queue says so calmly, and decisions use words, not glyphs', async () => {
    open('/tools/review', { 'GET /review/queue': [], 'GET /review/ready': [], 'GET /review/runs': [] }, USERS.admin)
    expect(await screen.findByText('Nothing waiting for review')).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/[✓✗⚑↻→]/)
  })
})

describe('Provenance', () => {
  it('shows 25 processes at a time, each a link that opens it', async () => {
    const many = Array.from({ length: 30 }, (_, i) => ({ id: `p-${i}`, name: `Process ${i}`, n_exchanges: 2, dqi_mean: 2, gapfill_level: 1 }))
    open('/tools/provenance', { 'GET /provenance/processes': many, 'GET /provenance/signoff': [] })
    expect(await screen.findByRole('link', { name: 'Process 0' })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Process 29' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Show 5 more' }))
    expect(screen.getByRole('link', { name: 'Process 29' }).getAttribute('href')).toBe('/tools/provenance?process=p-29')
    expect(visibleText()).not.toMatch(CODES)
  })
})

describe('About', () => {
  it('lists the release, the downloads one per line, and the sources', async () => {
    open('/tools/about', { 'GET /meta/release': { version: 'v0.9.0', git_sha: 'abc123', data_hash: 'f00d', created_at: '2026-12-01T10:00:00Z' },
      'GET /sources': [{ id: 's1', title: 'CEA CO2 database', publisher: 'CEA', layer: 'grid', tier: 1, licence: 'GODL', status: 'loaded', url: 'https://cea.nic.in' }] })
    expect(await screen.findByText('v0.9.0')).toBeTruthy()
    expect(screen.getByText('1 Dec 2026')).toBeTruthy()
    expect(screen.getAllByRole('link', { name: 'Methodology' }).some((a) => a.getAttribute('href')?.endsWith('/files/methodology.md'))).toBe(true)
    expect(await screen.findByRole('link', { name: 'CEA CO2 database' })).toBeTruthy()
    expect(visibleText()).not.toMatch(CODES)
  })
})

describe('State map', () => {
  it('draws from the theme and offers the figures as a table', async () => {
    const geo = { attribution: 'Boundaries: test', features: [{ properties: { code: 'IN-MH', name: 'Maharashtra' } }, { properties: { code: 'IN-KA', name: 'Karnataka' } }] }
    const f = open('/tools/map', { 'POST /map': { metric: 'p_bev_lower', unit: 'share', values: [{ state: 'IN-MH', value: 0.95 }] } })
    // the boundaries are a static file of the site, not an API call
    const apiFetch = globalThis.fetch
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
      (String(input).startsWith('/geo/') ? Promise.resolve(new Response(JSON.stringify(geo))) : apiFetch(input, init)))
    expect(await screen.findByRole('heading', { name: 'State map', level: 1 })).toBeTruthy()
    expect(await screen.findByText(/Grey: no data for Karnataka/)).toBeTruthy()
    expect(screen.getByText('Boundaries: test. Boundaries are for display only.')).toBeTruthy()
    expect(callsTo(f, 'POST /map')[0].body.metric).toBe('p_bev_lower')
    expect(visibleText()).not.toMatch(CODES)
  })

  it('never shows the last metric\'s figures under a newly chosen metric while its answer loads', async () => {
    const geo = { attribution: 'Boundaries: test', features: [{ properties: { code: 'IN-MH', name: 'Maharashtra' } }] }
    open('/tools/map', { 'POST /map': (init: RequestInit | undefined) => (JSON.parse(String(init?.body)).metric === 'p_bev_lower'
      ? { metric: 'p_bev_lower', unit: 'share', values: [{ state: 'IN-MH', value: 0.95 }] } : { pending: true }) })
    const apiFetch = globalThis.fetch
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
      (String(input).startsWith('/geo/') ? Promise.resolve(new Response(JSON.stringify(geo))) : apiFetch(input, init)))
    const table = async () => within(await screen.findByRole('table', { hidden: true })).queryAllByRole('row', { hidden: true })
    await waitFor(async () => expect((await table()).length).toBe(2), { timeout: 5000 })      // a header and Maharashtra
    fireEvent.click(screen.getByRole('radio', { name: /Difference/ }))
    // the old answer (0.95, a chance) must not be read as "+1 g CO₂e/km" under the new title: the table waits empty
    await waitFor(async () => expect((await table()).map((r) => r.textContent).join('/')).not.toMatch(/Maharashtra/), { timeout: 5000 })
  })
})
