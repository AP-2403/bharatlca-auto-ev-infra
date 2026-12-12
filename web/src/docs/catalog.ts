/*
Which documents the app shows (/docs), in which topic, and how each is loaded.

Assumptions (Documentation pages):
  A-DOCS-01  Only public documentation is shown: the README's quick-start section and the docs/ files listed in DOCS
             below. Internal working files (docs/demo_script.md, docs/remaining_work.md, handover/) are not listed
             and not matched by the bundling glob, so they are neither shown nor shipped in the web bundle.
  A-DOCS-02  The Markdown is bundled when the app is built (import.meta.glob ?raw, one small chunk per file), so the
             pages need no network and work in the offline image; they show the files as they were at build time.
  A-DOCS-03  Markdown is rendered with marked (GitHub-flavoured) and the HTML is sanitised with DOMPurify (HTML
             profile only). Raw HTML in a document is shown as text, not interpreted (markdown.ts).
  A-DOCS-04  Links between bundled documents open the page in the app (/docs/<slug>); links to other repository files
             go to the GitHub repository on the main branch (not the commit the app was built from, so the file there
             can be newer); links to other sites open in a new tab with rel=noreferrer (markdown.ts).
  A-DOCS-05  "Getting started" is README.md from the "## Quick start" heading up to the next "## " heading, after a
             one-line note naming its source; if that heading is missing the page says so and links the README.
  A-DOCS-06  The short page names and one-line descriptions in the page list and on the index are written for the
             app (DOCS below), not taken from the files; each page shows the document's own title.
  A-DOCS-07  The documentation is public: no sign-in, like the landing page.
*/
import { REPO } from './markdown'

export type Topic = 'Getting started' | 'Method' | 'Data and quality' | 'Case studies' | 'Validation' | 'Roadmap'
export const TOPICS: Topic[] = ['Getting started', 'Method', 'Data and quality', 'Case studies', 'Validation', 'Roadmap']

export type Doc = {
  slug: string
  /** repository path of the source file */
  path: string
  /** short name for the page list (the page itself shows the document's own title) */
  label: string
  topic: Topic
  blurb: string
}

// Public documentation only (A-DOCS-01). Internal working files (docs/demo_script.md, docs/remaining_work.md,
// handover/) are not listed here and not matched by the glob below, so they never enter the bundle.
export const DOCS: Doc[] = [
  { slug: 'getting-started', path: 'README.md', label: 'Run it yourself', topic: 'Getting started',
    blurb: 'Start the database, the API and this app on your own machine, the offline demo image, and how sign-in and roles work.' },
  { slug: 'methodology', path: 'docs/methodology.md', label: 'Methodology', topic: 'Method',
    blurb: 'How life-cycle results for Indian cars are calculated: goal and scope, the engine, uncertainty, validation, data quality and limitations.' },
  { slug: 'ef31-indicators', path: 'docs/ef31_indicators.md', label: 'Impacts beyond climate', topic: 'Method',
    blurb: 'Particulate matter, acidification, water use and minerals per EF 3.1, and how they are calculated.' },
  { slug: 'n5-io-closure', path: 'docs/n5_io_closure.md', label: 'Closing the supply chain', topic: 'Method',
    blurb: 'An optional estimate, from EXIOBASE India, of the supply-chain emissions a process model leaves out.' },
  { slug: 'data-collection-framework', path: 'docs/data_collection_framework.md', label: 'Adding data', topic: 'Data and quality',
    blurb: 'How data enters the database: what every value must carry, the templates, AI curation and the steps for adding a dataset.' },
  { slug: 'assumptions-register', path: 'docs/assumptions_register.md', label: 'Assumptions register', topic: 'Data and quality',
    blurb: 'Every modelling assumption with its ID and status, linked to the code that applies it.' },
  { slug: 'cafe-cross-check', path: 'docs/cafe_cross_check.md', label: 'CAFE III cross-check', topic: 'Case studies',
    blurb: 'Life-cycle evidence for the case-study cars set against CAFE III super credits and neutrality factors.' },
  { slug: 'cs-c-body-materials', path: 'docs/cs_c_body_materials.md', label: 'Lighter body materials', topic: 'Case studies',
    blurb: 'A body-in-white in other materials: production emissions against the use-phase saving of a lighter car.' },
  { slug: 'cs-e3w', path: 'docs/cs_e3w.md', label: 'Electric three-wheeler', topic: 'Case studies',
    blurb: 'An L5 electric three-wheeler against a CNG auto-rickshaw over its life.' },
  { slug: 'validation-report', path: 'docs/validation_report.md', label: 'Validation report', topic: 'Validation',
    blurb: 'The four checks: consistency, benchmarks, AI extraction accuracy and method sensitivity.' },
  { slug: 'scalability-roadmap', path: 'docs/scalability_roadmap.md', label: 'Scalability roadmap', topic: 'Roadmap',
    blurb: 'Four phases for hosting and extending the database, and what each one needs.' },
]

const BY_SLUG = new Map(DOCS.map((d) => [d.slug, d]))
const BY_PATH = new Map(DOCS.map((d) => [d.path, d]))
export const docBySlug = (slug: string | undefined) => (slug ? BY_SLUG.get(slug) : undefined)
/** Repository path -> slug, for rewriting links between the documents. */
export const slugOfPath = (path: string) => BY_PATH.get(path)?.slug
export const githubUrl = (d: Doc) => `${REPO}/blob/main/${d.path}`

// Literal list: only these files are bundled (paths are relative to this file).
const FILES = import.meta.glob<string>([
  '../../../README.md',
  '../../../docs/methodology.md',
  '../../../docs/ef31_indicators.md',
  '../../../docs/n5_io_closure.md',
  '../../../docs/data_collection_framework.md',
  '../../../docs/assumptions_register.md',
  '../../../docs/cafe_cross_check.md',
  '../../../docs/cs_c_body_materials.md',
  '../../../docs/cs_e3w.md',
  '../../../docs/validation_report.md',
  '../../../docs/scalability_roadmap.md',
], { query: '?raw', import: 'default' })

/** Paths of the bundled files, repository-relative (for the test that every listed page has a source). */
export const bundledPaths = () => Object.keys(FILES).map((k) => k.replace(/^(\.\.\/)+/, ''))

/** The "Getting started" page: the README's quick-start section (from "## Quick start" to the next "## "). */
export function gettingStarted(readme: string): string {
  const lines = readme.split('\n')
  const start = lines.findIndex((l) => /^## Quick start/.test(l))
  if (start < 0) return `# Getting started\n\nThe quick-start section was not found in README.md; read the [README on GitHub](${REPO}#readme).`
  let end = lines.findIndex((l, i) => i > start && /^## /.test(l))
  if (end < 0) end = lines.length
  return [
    '# Getting started',
    '',
    `This page is the quick-start section of the project [README](${REPO}#readme): how to run the database, the API and this app on your own machine, and how sign-in works.`,
    '',
    ...lines.slice(start, end),
  ].join('\n')
}

/** Markdown source of one document. */
export async function loadDoc(d: Doc): Promise<string> {
  const load = FILES[`../../../${d.path}`]
  if (!load) throw new Error(`${d.path} is not bundled`)
  const md = await load()
  return d.path === 'README.md' ? gettingStarted(md) : md
}

/** Directory of a document's source, for resolving its relative links. */
export const baseDir = (d: Doc) => d.path.includes('/') ? d.path.slice(0, d.path.lastIndexOf('/')) : ''
