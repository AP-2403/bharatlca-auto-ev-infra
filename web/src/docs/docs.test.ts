// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { bundledPaths, DOCS, gettingStarted, loadDoc, slugOfPath } from './catalog'
import { REPO, renderMarkdown, rewriteHref } from './markdown'

import readme from '../../../README.md?raw'

// every .md file in docs/ (keys only; nothing is loaded)
const ON_DISK = new Set(Object.keys(import.meta.glob('../../../docs/*.md')).map((k) => k.replace(/^(\.\.\/)+/, '')))

describe('catalog', () => {
  it('bundles exactly the listed documents, and no internal working file', () => {
    expect(bundledPaths().sort()).toEqual(DOCS.map((d) => d.path).sort())
    for (const p of bundledPaths()) expect(p).not.toMatch(/demo_script|remaining_work|handover/)
  })

  it('has unique slugs and every listed file exists', () => {
    expect(new Set(DOCS.map((d) => d.slug)).size).toBe(DOCS.length)
    for (const d of DOCS) if (d.path !== 'README.md') expect(ON_DISK.has(d.path), d.path).toBe(true)
    expect(ON_DISK.has('docs/remaining_work.md')).toBe(true) // the glob above does see the folder
  })

  it('loads every page and gives it a title', async () => {
    for (const d of DOCS) {
      const page = renderMarkdown(await loadDoc(d), 'docs', slugOfPath)
      expect(page.title, d.slug).not.toBe('')
    }
  })

  it('takes Getting started from the README quick-start section', () => {
    const md = gettingStarted(readme)
    expect(md).toMatch(/^# Getting started/)
    expect(md).toContain('## Quick start')
    expect(md).not.toContain('## Frozen contracts')
    expect(gettingStarted('# x\n\nno such section')).toContain('was not found')
  })
})

describe('links', () => {
  it('rewrites links between documents, to repository files and leaves others alone', () => {
    expect(rewriteHref('assumptions_register.md', 'docs', slugOfPath)).toBe('/docs/assumptions-register')
    expect(rewriteHref('methodology.md#2-calculation-engine-pdf-43', 'docs', slugOfPath)).toBe('/docs/methodology#2-calculation-engine-pdf-43')
    expect(rewriteHref('../grid/state_factors.py', 'docs', slugOfPath)).toBe(`${REPO}/blob/main/grid/state_factors.py`)
    expect(rewriteHref('assumptions_register.csv', 'docs', slugOfPath)).toBe(`${REPO}/blob/main/docs/assumptions_register.csv`)
    expect(rewriteHref('demo_script.md', 'docs', slugOfPath)).toBe(`${REPO}/blob/main/docs/demo_script.md`)
    expect(rewriteHref('https://doi.org/x', 'docs', slugOfPath)).toBe('https://doi.org/x')
    expect(rewriteHref('#top', 'docs', slugOfPath)).toBe('#top')
  })

  it('opens external links in a new tab, keeps internal ones in the app', () => {
    const { html } = renderMarkdown('[a](https://example.org) [b](methodology.md) [c](../api/auth.py)', 'docs', slugOfPath)
    expect(html).toContain('<a target="_blank" rel="noreferrer" href="https://example.org">a</a>')
    expect(html).toContain('<a href="/docs/methodology">b</a>')
    expect(html).toContain(`href="${REPO}/blob/main/api/auth.py"`)
  })
})

describe('rendering', () => {
  it('gives headings unique ids and lists h2/h3', () => {
    const page = renderMarkdown('# Title\n\n## 1 Goal and scope (PDF §4.1)\n\n### Detail\n\n## Detail', 'docs', slugOfPath)
    expect(page.title).toBe('Title')
    expect(page.headings).toEqual([
      { id: '1-goal-and-scope-pdf-41', depth: 2, text: '1 Goal and scope (PDF §4.1)' },
      { id: 'detail', depth: 3, text: 'Detail' },
      { id: 'detail-1', depth: 2, text: 'Detail' },
    ])
    expect(page.html).toContain('id="1-goal-and-scope-pdf-41"')
  })

  it('shows raw HTML as text and strips scripts', () => {
    const { html } = renderMarkdown("a 'production, <vehicle>' b\n\n<script>alert(1)</script>\n\n[x](javascript:alert(1))", 'docs', slugOfPath)
    expect(html).toContain('&lt;vehicle&gt;')
    expect(html).not.toContain('<script')
    expect(html).not.toContain('javascript:')
  })

  it('wraps tables in a scrolling box', () => {
    const { html } = renderMarkdown('| ID | Text |\n|---|---|\n| A-N1-01 | some words |', 'docs', slugOfPath)
    expect(html).toMatch(/<div class="doc-table" tabindex="0" role="region" aria-label="Table"><table>/)
    expect(html).toContain('<td class="nw">A-N1-01</td>')
  })

  it('wraps each block of code with a Copy button and puts a hint under each table', () => {
    const html = renderMarkdown('```\nGHG = a + b\n```\n\n| a | b |\n| - | - |\n| 1 | 2 |\n', 'docs', slugOfPath).html
    expect(html).toMatch(/<div class="doc-code"><button type="button" class="doc-copy" aria-label="Copy this code">Copy<\/button><pre>/)
    expect(html).toMatch(/<\/div>\s*<p class="doc-table-hint">/)
  })
})
