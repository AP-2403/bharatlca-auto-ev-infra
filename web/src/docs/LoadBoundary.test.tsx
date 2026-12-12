// @vitest-environment jsdom
// The lazily loaded docs: a chunk that fails to load reloads the page once, then shows a message in place of a blank
// page; a later successful load clears the mark.
import { render, screen } from '@testing-library/react'
import { lazy, Suspense } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LoadBoundary from './LoadBoundary'
import { loadOnce } from './loadOnce'

const FLAG = 'test-chunk-reload'
beforeEach(() => sessionStorage.clear())

describe('loadOnce', () => {
  it('reloads once on the first failure, then lets the error through', async () => {
    const reload = vi.fn()
    const failing = () => Promise.reject(new TypeError('Failed to fetch dynamically imported module'))
    let settled = false
    void loadOnce(failing, FLAG, reload).finally(() => { settled = true })
    await Promise.resolve(); await Promise.resolve()
    expect(reload).toHaveBeenCalledTimes(1)
    expect(settled).toBe(false)                                   // nothing renders while the page reloads
    await expect(loadOnce(failing, FLAG, reload)).rejects.toThrow('dynamically imported')
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('clears the mark after a successful load', async () => {
    sessionStorage.setItem(FLAG, '1')
    await expect(loadOnce(() => Promise.resolve('ok'), FLAG, vi.fn())).resolves.toBe('ok')
    expect(sessionStorage.getItem(FLAG)).toBeNull()
  })
})

describe('LoadBoundary', () => {
  it('shows a calm message instead of a blank page when the screen cannot load', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})        // React reports the caught error
    sessionStorage.setItem(FLAG, '1')                              // already reloaded once
    const Broken = lazy(() => loadOnce<{ default: () => null }>(() => Promise.reject(new Error('chunk gone')), FLAG))
    render(<LoadBoundary what="documentation"><Suspense fallback={null}><Broken /></Suspense></LoadBoundary>)
    expect(await screen.findByRole('heading', { name: 'The documentation could not be opened' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Reload the page' })).toBeTruthy()
  })
})
