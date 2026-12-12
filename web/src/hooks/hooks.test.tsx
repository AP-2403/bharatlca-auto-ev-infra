// @vitest-environment jsdom
// The shared hooks: loading data without stale answers, running one action at a time, what happens on every move
// between pages, the tab title, chart colours that follow the theme, and closing a box.
import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { useRef, useState } from 'react'
import { MemoryRouter, useNavigate } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { setTheme } from '../theme'
import { MAIN_ID, OK_MS, pageTitle, readChartTheme, useAction, useChartTheme, useDismiss, useFocusBack, useLoad, useNarrow, useRouteEffects, useTitle } from './index'

/** A promise the test settles by hand. */
function deferred<T>() {
  let resolve!: (v: T) => void, reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

describe('useLoad', () => {
  it('loads for the key, then hands back the data', async () => {
    const load = vi.fn(async (_signal: AbortSignal) => ['a', 'b'])
    const { result } = renderHook(() => useLoad('rows', load))
    expect(result.current).toMatchObject({ data: null, error: null, loading: true, stale: false })
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data).toEqual(['a', 'b'])
    expect(load).toHaveBeenCalledOnce()
    expect(load.mock.calls[0][0]).toBeInstanceOf(AbortSignal)
  })

  it('makes no request while the key is null', () => {
    const load = vi.fn(async () => 1)
    const { result } = renderHook(() => useLoad(null, load))
    expect(result.current).toMatchObject({ data: null, error: null, loading: false, stale: false })
    expect(load).not.toHaveBeenCalled()
  })

  it('a slow earlier answer is cancelled and never overwrites a later one', async () => {
    const first = deferred<string>(), second = deferred<string>()
    const signals: AbortSignal[] = []
    const load = (key: string) => (signal: AbortSignal) => { signals.push(signal); return key === 'one' ? first.promise : second.promise }
    const { result, rerender } = renderHook(({ k }) => useLoad(k, load(k)), { initialProps: { k: 'one' } })
    rerender({ k: 'two' })
    expect(signals[0].aborted).toBe(true)
    expect(signals[1].aborted).toBe(false)
    await act(async () => { second.resolve('answer for two') })
    expect(result.current.data).toBe('answer for two')
    await act(async () => { first.resolve('late answer for one') })
    expect(result.current.data).toBe('answer for two')
    expect(result.current.loading).toBe(false)
  })

  it('keeps the last answer on screen, marked stale, while the next key loads', async () => {
    const next = deferred<string>()
    const { result, rerender } = renderHook(({ k }) => useLoad(k, () => (k === 'p1' ? Promise.resolve('page 1') : next.promise)), { initialProps: { k: 'p1' } })
    await waitFor(() => expect(result.current.data).toBe('page 1'))
    expect(result.current.stale).toBe(false)
    rerender({ k: 'p2' })
    expect(result.current).toMatchObject({ data: 'page 1', loading: true, stale: true, error: null })
    await act(async () => { next.resolve('page 2') })
    expect(result.current).toMatchObject({ data: 'page 2', loading: false, stale: false })
  })

  it('keeps a failure as an error (never an empty list), and reload asks again', async () => {
    let fail = true
    const load = vi.fn(async () => { if (fail) throw new ApiError(503, 'Database not reachable.'); return ['row'] })
    const { result } = renderHook(() => useLoad('rows', load))
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data).toBeNull()
    expect(result.current.error).toBeInstanceOf(ApiError)
    fail = false
    act(() => result.current.reload())
    expect(result.current).toMatchObject({ loading: true, error: null })
    await waitFor(() => expect(result.current.data).toEqual(['row']))
    expect(result.current.error).toBeNull()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('a cancelled request is not an error, and something thrown that is not an Error still becomes one', async () => {
    const abort = Object.assign(new Error('The operation was aborted.'), { name: 'AbortError' })
    const a = renderHook(() => useLoad('x', () => Promise.reject(abort)))
    await act(async () => {})
    expect(a.result.current).toMatchObject({ error: null, loading: true })
    const b = renderHook(() => useLoad('y', () => Promise.reject('plain text')))
    await waitFor(() => expect(b.result.current.error?.message).toBe('plain text'))
  })

  it('cancels its request when the screen goes away', () => {
    let seen: AbortSignal | null = null
    const { unmount } = renderHook(() => useLoad('x', (signal) => { seen = signal; return new Promise(() => {}) }))
    unmount()
    expect((seen as AbortSignal | null)?.aborted).toBe(true)
  })

  it('uses the newest load function without asking again when only the function changed', async () => {
    const load = vi.fn(async () => 1)
    const { rerender, result } = renderHook(({ n }) => useLoad('same', () => load().then(() => n)), { initialProps: { n: 1 } })
    await waitFor(() => expect(result.current.data).toBe(1))
    rerender({ n: 2 })
    await act(async () => {})
    expect(load).toHaveBeenCalledOnce()
  })
})

describe('useNarrow', () => {
  it('follows the phone width (600px) as the screen changes', () => {
    let matches = true
    let fire = () => {}
    const spy = vi.spyOn(window, 'matchMedia').mockImplementation((q: string) => ({
      media: q, get matches() { return matches }, onchange: null,
      addEventListener: (_: string, cb: () => void) => { fire = cb }, removeEventListener: () => {},
      addListener: () => {}, removeListener: () => {}, dispatchEvent: () => true,
    }) as unknown as MediaQueryList)
    const { result } = renderHook(() => useNarrow())
    expect(spy).toHaveBeenCalledWith('(max-width: 600px)')
    expect(result.current).toBe(true)
    act(() => { matches = false; fire() })
    expect(result.current).toBe(false)
    spy.mockRestore()
  })
})

describe('useAction', () => {
  afterEach(() => { vi.useRealTimers() })

  it('is busy by name while the action runs, then shows the good news', async () => {
    const work = deferred<{ id: number }>()
    const { result } = renderHook(() => useAction())
    let out: Promise<{ id: number } | undefined>
    act(() => { out = result.current.run('save', () => work.promise, (r) => `Saved as ${r.id}.`) })
    expect(result.current).toMatchObject({ busy: 'save', ok: null, bad: null })
    await act(async () => { work.resolve({ id: 7 }) })
    expect(result.current).toMatchObject({ busy: null, ok: 'Saved as 7.', bad: null })
    expect(await out!).toEqual({ id: 7 })
  })

  it('good news fades by itself', async () => {
    vi.useFakeTimers()
    const { result } = renderHook(() => useAction())
    await act(async () => { await result.current.run('save', async () => 1, 'Saved.') })
    expect(result.current.ok).toBe('Saved.')
    act(() => { vi.advanceTimersByTime(OK_MS - 1) })
    expect(result.current.ok).toBe('Saved.')
    act(() => { vi.advanceTimersByTime(2) })
    expect(result.current.ok).toBeNull()
  })

  it('says a failure in one plain sentence and returns nothing; the next run clears it', async () => {
    const { result } = renderHook(() => useAction())
    let out: unknown = 'unset'
    await act(async () => { out = await result.current.run('delete', async () => { throw new ApiError(500, 'psycopg.OperationalError: connection refused') }, 'Deleted.') })
    expect(out).toBeUndefined()
    expect(result.current).toMatchObject({ busy: null, ok: null, bad: 'Something went wrong on the server. Try again in a moment.' })
    await act(async () => { await result.current.run('delete', async () => { throw new TypeError('Failed to fetch') }) })
    expect(result.current.bad).toBe('Cannot reach the server. Check your connection, then try again.')
    await act(async () => { await result.current.run('delete', async () => { throw new ApiError(409, 'That name is already taken. Choose another.') }) })
    expect(result.current.bad).toBe('That name is already taken. Choose another.')
    await act(async () => { await result.current.run('delete', async () => 1, 'Deleted.') })
    expect(result.current).toMatchObject({ ok: 'Deleted.', bad: null })
    act(() => result.current.clear())
    expect(result.current).toMatchObject({ ok: null, bad: null })
  })

  it('a cancelled action shows no error, and nothing is set after the screen has gone', async () => {
    const { result, unmount } = renderHook(() => useAction())
    await act(async () => { await result.current.run('x', async () => { throw new DOMException('gone', 'AbortError') }) })
    expect(result.current.bad).toBeNull()
    const work = deferred<number>()
    const warn = vi.spyOn(console, 'error').mockImplementation(() => {})
    let out: Promise<number | undefined>
    act(() => { out = result.current.run('x', () => work.promise, 'Done.') })
    unmount()
    work.resolve(1)
    expect(await out!).toBe(1)
    expect(warn).not.toHaveBeenCalled()
    warn.mockRestore()
  })
})

describe('useTitle', () => {
  it('names the tab "<Page> · BharatLCA", and the landing page keeps its own line', () => {
    expect(pageTitle('Compare')).toBe('Compare · BharatLCA')
    expect(pageTitle('')).toBe('BharatLCA')
    expect(pageTitle('An open database', true)).toBe('An open database')
    const { rerender } = renderHook(({ t, bare }) => useTitle(t, { bare }), { initialProps: { t: 'Compare', bare: false } })
    expect(document.title).toBe('Compare · BharatLCA')
    rerender({ t: 'Battery', bare: false })
    expect(document.title).toBe('Battery · BharatLCA')
    rerender({ t: 'India’s open life-cycle database', bare: true })
    expect(document.title).toBe('India’s open life-cycle database')
  })
})

describe('useRouteEffects', () => {
  afterEach(() => { vi.useRealTimers(); document.getElementById('route-announcer')?.remove() })

  function Pages() {
    useRouteEffects()
    const go = useNavigate()
    return (
      <>
        <button type="button" onClick={() => { document.title = 'Compare · BharatLCA'; go('/tools/compare') }}>compare</button>
        <button type="button" onClick={() => go('/tools/compare?vehicle=2')}>query</button>
        <button type="button" onClick={() => { document.title = 'Methodology · BharatLCA'; go('/docs/methodology#scope') }}>hash</button>
        <main id={MAIN_ID} tabIndex={-1}>page</main>
      </>
    )
  }
  const show = () => render(<MemoryRouter initialEntries={['/tools']}><Pages /></MemoryRouter>)

  it('leaves the first page of a visit alone', () => {
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    show()
    expect(scroll).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(document.body)
    expect(document.getElementById('route-announcer')).toBeNull()
    scroll.mockRestore()
  })

  it('on a move to another page: back to the top, the focus on the page, and the title read out', () => {
    vi.useFakeTimers()
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    show()
    const btn = screen.getByRole('button', { name: 'compare' })
    btn.focus()
    fireEvent.click(btn)
    expect(scroll).toHaveBeenCalledWith(0, 0)
    expect(document.activeElement).toBe(screen.getByRole('main'))
    act(() => { vi.advanceTimersByTime(200) })
    const live = document.getElementById('route-announcer') as HTMLElement
    expect(live.getAttribute('aria-live')).toBe('polite')
    expect(live.className).toBe('sr-only')
    expect(live.textContent).toBe('Compare · BharatLCA')
    scroll.mockRestore()
  })

  it('a new ?query on the same page is the page’s own business', () => {
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    show()
    fireEvent.click(screen.getByRole('button', { name: 'compare' }))
    scroll.mockClear()
    const q = screen.getByRole('button', { name: 'query' })
    q.focus()
    fireEvent.click(q)
    expect(scroll).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(q)
    scroll.mockRestore()
  })

  it('an address that names a heading is not scrolled back to the top', () => {
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    show()
    fireEvent.click(screen.getByRole('button', { name: 'hash' }))
    expect(scroll).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(screen.getByRole('main'))
    scroll.mockRestore()
  })
})

describe('useChartTheme', () => {
  it('reads the colours from the tokens on the page, falling back to the light values where there is no stylesheet', () => {
    const el = document.createElement('div')
    el.style.setProperty('--text', ' #101010 ')
    el.style.setProperty('--series-1', '#123456')
    el.style.setProperty('--ramp-7', '#000001')
    document.body.append(el)
    const t = readChartTheme('dark', el)
    expect(t.scheme).toBe('dark')
    expect(t.text).toBe('#101010')
    expect(t.series).toHaveLength(4)
    expect(t.series[0]).toBe('#123456')
    expect(t.series[1]).toBe('#f47230')                 // not set on the page: the fallback
    expect(t.ramp).toHaveLength(7)
    expect(t.ramp[6]).toBe('#000001')
    expect(t.tooltip).toEqual({ backgroundColor: t.surface, borderColor: t.line, textStyle: { color: '#101010' } })
    expect(t.animation).toBe(true)
    el.remove()
  })

  it('turns animation off for a person who asked for less motion', () => {
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduced-motion'), addEventListener() {}, removeEventListener() {} }))
    expect(readChartTheme('light').animation).toBe(false)
    vi.unstubAllGlobals()
  })

  it('follows the theme switch live, and keeps the same object while nothing changed', () => {
    const { result, rerender } = renderHook(() => useChartTheme())
    const first = result.current
    expect(first.scheme).toBe('light')
    rerender()
    expect(result.current).toBe(first)
    act(() => setTheme('dark', { save: false }))
    expect(result.current.scheme).toBe('dark')
    expect(result.current).not.toBe(first)
    act(() => setTheme('system', { save: false }))
    expect(result.current.scheme).toBe('light')
  })
})

describe('useDismiss and useFocusBack', () => {
  function Box() {
    const [open, setOpen] = useState(false)
    const box = useRef<HTMLDivElement>(null)
    const btn = useRef<HTMLButtonElement>(null)
    useDismiss(open, box, () => setOpen(false))
    useFocusBack(open, btn)
    return (
      <>
        <div ref={box}>
          <button ref={btn} type="button" onClick={() => setOpen(true)}>open</button>
          {open && <input aria-label="inside" />}
        </div>
        <p>outside</p>
      </>
    )
  }

  it('closes on Escape and on a press outside, not on a press inside, and puts the focus back on the opener', () => {
    render(<Box />)
    const opener = screen.getByRole('button', { name: 'open' })
    fireEvent.click(opener)
    screen.getByLabelText('inside').focus()
    fireEvent.mouseDown(screen.getByLabelText('inside'))
    fireEvent.keyDown(document, { key: 'a' })
    expect(screen.getByLabelText('inside')).toBeTruthy()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByLabelText('inside')).toBeNull()
    expect(document.activeElement).toBe(opener)
    fireEvent.click(opener)
    fireEvent.pointerDown(screen.getByText('outside'))
    expect(screen.queryByLabelText('inside')).toBeNull()
  })

  it('listens only while open', () => {
    const add = vi.spyOn(document, 'addEventListener')
    render(<Box />)
    expect(add.mock.calls.filter(([type]) => type === 'keydown' || type === 'pointerdown')).toHaveLength(0)
    add.mockRestore()
  })
})
