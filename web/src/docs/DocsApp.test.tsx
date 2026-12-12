// @vitest-environment jsdom
// Docs routing and scrolling: a stray deeper path shows "not in the docs" inside the layout, and clicking the
// heading already in the address scrolls to it again.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { CONFIG, mockApi } from '../test/mockApi'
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
    expect(screen.getByRole('complementary', { name: 'Documentation pages' })).toBeTruthy()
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
})
