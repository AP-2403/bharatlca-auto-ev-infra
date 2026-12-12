// Charts > Overview: what is in the database, where it comes from, and what the vehicles are made of.
import { useCallback, useMemo } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import { db, filteredPath, tablePath, type DbSchemaMap, type DbStats, type StatsQuery } from '../../api/db'
import { ErrorNote, Loading } from '../../components'
import { useLoad } from '../../hooks'
import { fmtInt } from '../../lib/format'
import { fmtValue, keyText } from '../chartText'
import { Bars, ChartCard, Heat, Stacked, Tile, type Datum, type Part, type TableTwin } from '../DbChart'
import type { DbOutlet } from '../shared'
import { eq, narrowed, num, opt } from './common'

const DQI: [string, string][] = [
  ['dqi_reliability', 'Reliability'],
  ['dqi_completeness', 'Completeness'],
  ['dqi_temporal', 'Time'],
  ['dqi_geographic', 'Geography'],
  ['dqi_technological', 'Technology'],
]
const SCORES = ['1', '2', '3', '4', '5']

type OverviewData = {
  schema: DbSchemaMap | null
  signed: number | null
  dqi: (DbStats | null)[]
  gap: DbStats | null
  how: DbStats | null
  howSigned: DbStats | null
  tier: DbStats | null
  publisher: DbStats | null
  bom: DbStats | null
  bomVehicle: Record<string, string>
}

async function loadOverview(signal?: AbortSignal): Promise<OverviewData> {
  const count = (table: string, group: string, extra: Partial<StatsQuery> = {}) => opt(db.stats({ table, group_by: [group], limit: 100, ...extra }, signal))
  const [schema, signed, gap, how, howSigned, tier, publisher, bom, boms, vehicles, ...dqi] = await Promise.all([
    opt(db.schema(signal)),
    opt(db.rows('provenance', { limit: 1, filters: ['approver:notnull'] }, signal).then((r) => r.total)),
    count('process', 'gapfill_level', { order: 'key' }),
    count('provenance', 'extractor'),
    count('provenance', 'extractor', { filters: ['approver:notnull'] }),
    count('source', 'tier', { order: 'key' }),
    count('source', 'publisher', { limit: 12 }),
    opt(db.stats({ table: 'bom_item', group_by: ['bom_id', 'component'], measure: 'sum', column: 'mass_kg', limit: 1000 }, signal)),
    opt(db.rows('bom', { limit: 500 }, signal)),
    opt(db.rows('vehicle', { limit: 500 }, signal)),
    ...DQI.map(([col]) => count('exchange', col, { order: 'key' })),
  ])
  const vName: Record<string, string> = {}
  for (const v of vehicles?.rows ?? []) vName[String(v.id)] = String(v.name ?? v.id)
  const bomVehicle: Record<string, string> = {}
  for (const b of boms?.rows ?? []) bomVehicle[String(b.id)] = vName[String(b.vehicle_id)] ?? String(b.vehicle_id ?? b.id)
  return { schema, signed, dqi, gap, how, howSigned, tier, publisher, bom, bomVehicle }
}

/** A column note such as "1 first thing 2 second thing" as "1 first thing · 2 second thing". */
function legendText(note: string | undefined): string | undefined {
  return note?.replace(/[,;]?\s+(?=[2-9]\s+[A-Za-z])/g, ' · ')
}

export default function Overview() {
  const { tables } = useOutletContext<DbOutlet>()
  const go = useNavigate()
  const res = useLoad('viz-overview', loadOverview)
  const o = res.data

  const describe = useCallback((table: string, column: string) =>
    o?.schema?.tables.find((t) => t.name === table)?.columns.find((c) => c.name === column)?.description ?? undefined, [o])

  const perTable = useMemo(() => [...tables].filter((t) => t.rows > 0).sort((a, b) => b.rows - a.rows), [tables])
  const perTableData = useMemo<Datum[]>(() => perTable.map((t) => ({ label: t.name, value: t.rows })), [perTable])

  const dqiMap = useMemo(() => {
    const m = new Map<string, number>()
    o?.dqi.forEach((s, y) => s?.rows.forEach((r) => m.set(`${keyText(r.keys[0])}/${y}`, num(r.value))))
    return m
  }, [o])
  const dqiValue = useCallback((x: number, y: number) => dqiMap.get(`${SCORES[x]}/${y}`) ?? 0, [dqiMap])
  const dqiLabels = useMemo(() => DQI.map(([, l]) => l), [])

  const gap = useMemo<Datum[]>(() => (o?.gap?.rows ?? []).map((r) => ({ label: `Level ${keyText(r.keys[0])}`, value: num(r.value) })), [o])
  const tier = useMemo<Datum[]>(() => (o?.tier?.rows ?? []).map((r) => ({ label: `Tier ${keyText(r.keys[0])}`, value: num(r.value) })), [o])
  const publisher = useMemo<Datum[]>(() => (o?.publisher?.rows ?? []).map((r) => ({ label: keyText(r.keys[0]), value: num(r.value) })), [o])

  const how = useMemo(() => {
    const rows = o?.how?.rows ?? []
    const ok = new Map((o?.howSigned?.rows ?? []).map((r) => [keyText(r.keys[0]), num(r.value)]))
    const labels = rows.map((r) => keyText(r.keys[0]))
    const signed = labels.map((l) => ok.get(l) ?? 0)
    const parts: Part[] = [
      { name: 'Signed off by a person', values: signed },
      { name: 'Waiting for review', values: rows.map((r, i) => num(r.value) - signed[i]), rest: true },
    ]
    return { labels, parts, keys: rows.map((r) => r.keys[0]) }
  }, [o])

  const bom = useMemo(() => {
    const rows = o?.bom?.rows ?? []
    const total = new Map<string, number>()
    const cell = new Map<string, number>()
    const ids: string[] = []
    for (const r of rows) {
      const id = keyText(r.keys[0]), comp = keyText(r.keys[1]), v = num(r.value)
      if (!Number.isFinite(v)) continue
      if (!ids.includes(id)) ids.push(id)
      total.set(comp, (total.get(comp) ?? 0) + v)
      cell.set(`${id}/${comp}`, v)
    }
    // the same component order in every panel, so the panels compare
    const comps = [...total.keys()].sort((a, b) => total.get(b)! - total.get(a)!)
    const max = Math.max(0, ...cell.values())
    const name = (id: string) => o?.bomVehicle[id] ?? id
    ids.sort((a, b) => name(a).localeCompare(name(b)))
    return {
      comps, max, ids,
      panels: ids.map((id) => ({ id, name: name(id), data: comps.map((c) => ({ label: c, value: cell.get(`${id}/${c}`) ?? 0 })) })),
      get: (id: string, c: string) => cell.get(`${id}/${c}`) ?? 0,
    }
  }, [o])

  if (res.error) return <ErrorNote error={res.error} onRetry={res.reload} />
  if (!o) return <Loading page label="Reading the database" />

  const total = tables.reduce((a, t) => a + t.rows, 0)
  const provenance = tables.find((t) => t.name === 'provenance')?.rows ?? 0
  const sources = tables.find((t) => t.name === 'source')?.rows
  const exchanges = tables.find((t) => t.name === 'exchange')?.rows ?? 0
  const link = (to: string, text: string) => <Link to={to}>{text}</Link>
  const linkOr = (to: string | null, text: string) => (to ? link(to, text) : text)
  const twin = (data: Datum[], head: [string, string], to?: (i: number) => string | null): TableTwin => ({
    head, rows: data.map((d, i) => [linkOr(to?.(i) ?? null, d.label), fmtValue(d.value)]),
  })
  const open = (to: string | null) => { if (to) go(to) }
  const biggest = perTable[0]

  return (
    <>
      <div className="dbv-tiles">
        <Tile label="Records" value={fmtInt(total)} sub={`in ${perTable.length} of ${tables.length} tables`} />
        {sources !== undefined && <Tile label="Source documents" value={fmtInt(sources)} sub={link(tablePath('source'), 'Open the sources')} />}
        {o.signed !== null && provenance > 0 && (
          <Tile label="Values signed off by a person" value={`${fmtInt(o.signed)} of ${fmtInt(provenance)}`} meter={o.signed / provenance}
            sub={link(filteredPath('provenance', ['approver:null']), `${fmtInt(provenance - o.signed)} waiting for review`)} />
        )}
        {o.schema && <Tile label="Links between tables" value={fmtInt(o.schema.relations.length)} sub={link('/db/schema', 'See how tables connect')} />}
      </div>

      <section className="dbv-part" aria-labelledby="dbv-what">
        <h2 id="dbv-what" className="dbv-part__title">What is in it</h2>
        <div className="dbv-charts">
          <ChartCard title="Records per table" sub="How much each table holds today."
            summary={biggest ? `Records per table, as bars; ${biggest.name} holds the most, ${fmtInt(biggest.rows)}.` : undefined}
            table={twin(perTableData, ['Table', 'Records'], (i) => tablePath(perTable[i].name))}>
            <Bars data={perTableData} measure="records" onPick={(i) => go(tablePath(perTable[i].name))} />
          </ChartCard>

          {o.dqi.some(Boolean) && (
            <ChartCard title={`Data quality of ${fmtInt(exchanges)} values`}
              sub="Each value in the exchange table carries five scores, from 1 (best) to 5 (worst). Each cell counts the values with that score; the darker, the more."
              summary="A grid of the five data-quality scores against the scores 1 to 5, with the number of values in each cell."
              table={{ head: ['Score', ...SCORES], rows: DQI.map(([col, label], y) => [label, ...SCORES.map((s, x) => {
                const v = dqiValue(x, y)
                return v ? link(filteredPath('exchange', [`${col}:eq:${s}`]), fmtValue(v)) : '0'
              })]) }}>
              <Heat xLabels={SCORES} yLabels={dqiLabels} value={dqiValue} measure="values" xName="score"
                onPick={(x, y) => go(filteredPath('exchange', [`${DQI[y][0]}:eq:${SCORES[x]}`]))} />
            </ChartCard>
          )}
        </div>
      </section>

      {(gap.length > 0 || tier.length > 0 || publisher.length > 0 || how.labels.length > 0) && (
        <section className="dbv-part" aria-labelledby="dbv-where">
          <h2 id="dbv-where" className="dbv-part__title">Where it comes from</h2>
          {/* one way of reading values is a sentence, not a one-bar chart */}
          {how.labels.length === 1 && (
            <p className="dbv-statement">
              All {fmtInt(how.parts[0].values[0] + how.parts[1].values[0])} provenance records were read by <strong>{how.labels[0]}</strong>;{' '}
              {link(filteredPath('provenance', ['approver:notnull']), `${fmtInt(how.parts[0].values[0])} are signed off by a person`)}.
            </p>
          )}
          <div className="dbv-charts">
            {gap.length > 0 && (
              <ChartCard title="How Indian is the data?" sub={legendText(describe('process', 'gapfill_level')) ?? 'Processes by gap-fill level.'}
                table={twin(gap, ['Gap-fill level', 'Processes'], (i) => narrowed('process', [eq('gapfill_level', o.gap!.rows[i].keys[0])]))}>
                <Bars data={gap} layout="columns" measure="processes" onPick={(i) => open(narrowed('process', [eq('gapfill_level', o.gap!.rows[i].keys[0])]))} />
              </ChartCard>
            )}

            {tier.length > 0 && (
              <ChartCard title="Sources by tier" sub={legendText(describe('source', 'tier')) ?? 'Source documents by tier.'}
                table={twin(tier, ['Tier', 'Sources'], (i) => narrowed('source', [eq('tier', o.tier!.rows[i].keys[0])]))}>
                <Bars data={tier} layout="columns" measure="sources" onPick={(i) => open(narrowed('source', [eq('tier', o.tier!.rows[i].keys[0])]))} />
              </ChartCard>
            )}

            {how.labels.length > 1 && (
              <ChartCard title="How each value got in" sub="Provenance records by the way the value was read, and how many a person has approved."
                table={{ head: ['Read by', 'Signed off', 'Waiting', 'All'], rows: how.labels.map((l, i) => [
                  linkOr(narrowed('provenance', [eq('extractor', how.keys[i])]), l), fmtValue(how.parts[0].values[i]), fmtValue(how.parts[1].values[i]), fmtValue(how.parts[0].values[i] + how.parts[1].values[i]),
                ]) }}>
                <Stacked labels={how.labels} parts={how.parts} measure="records"
                  onPick={(i, part) => open(narrowed('provenance', [eq('extractor', how.keys[i]), part === 0 ? 'approver:notnull' : 'approver:null']))} />
              </ChartCard>
            )}

            {publisher.length > 1 && (
              <ChartCard title="Who published the sources" sub={o.publisher!.truncated ? `The ${publisher.length} publishers with the most documents, of ${fmtInt(o.publisher!.groups)}.` : 'Source documents per publisher.'}
                table={twin(publisher, ['Publisher', 'Sources'], (i) => narrowed('source', [eq('publisher', o.publisher!.rows[i].keys[0])]))}>
                <Bars data={publisher} measure="sources" onPick={(i) => open(narrowed('source', [eq('publisher', o.publisher!.rows[i].keys[0])]))} />
              </ChartCard>
            )}
          </div>
        </section>
      )}

      {bom.panels.length > 0 && (
        <section className="dbv-part" aria-labelledby="dbv-vehicles">
          <h2 id="dbv-vehicles" className="dbv-part__title">The vehicles</h2>
          <ChartCard wide title="What each vehicle is made of" sub="Mass of each component group in kg, from the bill of materials. All panels share one scale and one order."
            table={{ head: ['Component', ...bom.panels.map((p) => p.name)], rows: bom.comps.map((c) => [c, ...bom.ids.map((id) => fmtValue(bom.get(id, c)))]) }}>
            <div className="dbv-multiples">
              {bom.panels.map((p) => (
                <div key={p.id}>
                  <h4 className="dbv-multiples__title">{p.name}</h4>
                  <Bars data={p.data} measure="kg" max={bom.max} onPick={(i) => open(narrowed('bom_item', [eq('bom_id', p.id), eq('component', bom.comps[i])]))} />
                </div>
              ))}
            </div>
          </ChartCard>
        </section>
      )}
    </>
  )
}
