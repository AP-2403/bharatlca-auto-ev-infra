// Charts (/db/visualize): ready-made charts of the whole database, a graph of how records link, and a chart builder
// for any table. Every number is read live from /db/stats, /db/tables and /db/graph; nothing is drawn from sample
// data. Pressing a bar or a cell opens the table browser on exactly those records. The three parts live in ./viz.
import { useSearchParams } from 'react-router-dom'
import { PageShell, Segmented } from '../components'
import Builder from './viz/Builder'
import Links from './viz/Links'
import Overview from './viz/Overview'
import './work.css'

type Tab = 'overview' | 'links' | 'builder'
const TABS: { value: Tab; label: string }[] = [
  { value: 'overview', label: 'Overview' },
  { value: 'links', label: 'Record links' },
  { value: 'builder', label: 'Chart builder' },
]

export default function DbVisualize() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.find((t) => t.value === params.get('tab'))?.value ?? 'overview'
  return (
    <PageShell title="Charts" tabTitle={`Charts: ${TABS.find((t) => t.value === tab)!.label}`} width="wide" align="start" className="dbw dbv"
      intro="Charts drawn from the live database. Press a bar or a cell to open the records behind it; every chart has its numbers as a table."
      actions={<Segmented label="Part" value={tab} options={TABS} onChange={(v) => setParams(v === 'overview' ? {} : { tab: v })} />}>
      {tab === 'overview' ? <Overview /> : tab === 'links' ? <Links /> : <Builder />}
    </PageShell>
  )
}
