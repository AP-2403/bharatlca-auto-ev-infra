// @vitest-environment jsdom
// Docs routing and scrolling: a stray deeper path shows "not in the docs" inside the layout, and clicking the
// heading already in the address scrolls to it again.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { CONFIG, mockApi } from '../test/mockApi'
import { DOCS } from './catalog'
import DocsApp from './DocsApp'

function renderDocs(at: string) {
  mockApi({ 'GET /auth/me': { user: null }, 'GET /auth/config': CONFIG })
  render(<MemoryRouter initialEntries={[at]}><AuthProvider><Routes><Route path="/docs/*" element={<DocsApp />} /></Routes></AuthProvider></MemoryRouter>)
}

const scrolled = vi.fn()
beforeEach(() => {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} }))
  vi.stubGlobal('scrollTo', () => {})
  Element.prototype.scrollIntoView = scrolled
})
afterEach(() => { delete (Element.prototype as Partial<Element>).scrollIntoView; scrolled.mockReset() })

describe('DocsApp', () => {
  it.each(['/docs/methodology/extra', '/docs/docs/methodology.md'])('shows "not in the docs" with the page list for %s', async (at) => {
    renderDocs(at)
    expect(await screen.findByRole('heading', { name: 'That page is not in the docs' })).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'Documentation pages' })).toBeTruthy()
  })

  it("lists the pages in the kit's side list, with a filter that narrows the groups and says when nothing matches", async () => {
    renderDocs('/docs')
    const side = await screen.findByRole('navigation', { name: 'Documentation pages' })
    const links = () => within(side).getAllByRole('link').map((l) => l.textContent)
    await waitFor(() => expect(links()).toHaveLength(DOCS.length + 1))
    expect(within(side).getAllByRole('heading', { level: 2 })[0].textContent).toBe('Docs')
    const filter = within(side).getByRole('searchbox', { name: 'Filter pages' })
    fireEvent.change(filter, { target: { value: DOCS[0].label } })
    await waitFor(() => expect(links()).toContain(DOCS[0].label))
    expect(links().length).toBeLessThan(DOCS.length + 1)
    fireEvent.change(filter, { target: { value: 'zzqqxx' } })
    expect(await within(side).findByText('No page matches “zzqqxx”.')).toBeTruthy()
    expect(links()).toEqual(['All documents'])
  })

  it('folds into the same "Go to" menu as every area, which moves only on a choice', async () => {
    renderDocs('/docs/methodology')
    const side = await screen.findByRole('navigation', { name: 'Documentation pages' })
    const doc = DOCS.find((d) => d.slug === 'methodology')
    const menu = within(side).getByRole('button', { name: `Go to: ${doc?.label}` })
    fireEvent.click(menu)
    await waitFor(() => expect(menu.getAttribute('aria-expanded')).toBe('true'))
    const panel = document.getElementById(menu.getAttribute('aria-controls') ?? '') as HTMLElement
    await waitFor(() => expect(document.activeElement?.getAttribute('aria-current')).toBe('page'))
    fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowDown' })
    expect(within(panel).getAllByRole('link')).toHaveLength(DOCS.length + 1)
    fireEvent.click(within(panel).getByRole('link', { name: 'All documents' }))
    expect(await screen.findByRole('heading', { name: 'Documentation', level: 1 })).toBeTruthy()
    await waitFor(() => expect(menu.getAttribute('aria-expanded')).toBe('false'))
  })

  it('scrolls to a heading again when its entry in "On this page" is clicked a second time', async () => {
    renderDocs('/docs/methodology')
    const toc = await screen.findByRole('navigation', { name: 'On this page' }, { timeout: 5000 })
    const link = within(toc).getAllByRole('link')[1]
    fireEvent.click(link)
    await waitFor(() => expect(scrolled).toHaveBeenCalledTimes(1))
    fireEvent.click(link)
    await waitFor(() => expect(scrolled).toHaveBeenCalledTimes(2))
  })

  it.each(['#50%', '#%E0%A4'])('a link with a stray or cut-off %% in its #part (%s) still opens the page', async (hash) => {
    renderDocs(`/docs/methodology${hash}`)
    expect(await screen.findByRole('navigation', { name: 'On this page' }, { timeout: 5000 })).toBeTruthy()
    await waitFor(() => expect(screen.queryByText(/could not be opened/)).toBeNull())
  })

  it('names the tab "<page> · BharatLCA" and lists every document as a card with its topic', async () => {
    renderDocs('/docs')
    expect(await screen.findByRole('heading', { name: 'Documentation', level: 1 })).toBeTruthy()
    await waitFor(() => expect(document.title).toBe('Documentation · BharatLCA'))
    expect(document.querySelectorAll('.docs-cards a.card')).toHaveLength(DOCS.length)
  })

  it('copies a block of code with its Copy button', async () => {
    const write = vi.fn(() => Promise.resolve())
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: write } })
    renderDocs('/docs/methodology')
    const [button] = await screen.findAllByRole('button', { name: 'Copy this code' }, { timeout: 5000 })
    fireEvent.click(button)
    await waitFor(() => expect(write).toHaveBeenCalledTimes(1))
    expect(button.textContent).toBe('Copied')
    vi.unstubAllGlobals()
  })
})
