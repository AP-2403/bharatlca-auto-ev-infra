// @vitest-environment jsdom
// Light / dark / follow-the-system: applied as data-theme on <html>, remembered in localStorage.
import { act, renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { applyTheme, initTheme, setTheme, setThemeSaver, useTheme } from './theme'

const KEY = 'bharatlca.theme'
const html = () => document.documentElement

describe('applyTheme', () => {
  it('sets data-theme for light and dark, and removes it for system', () => {
    applyTheme('dark')
    expect(html().getAttribute('data-theme')).toBe('dark')
    applyTheme('light')
    expect(html().getAttribute('data-theme')).toBe('light')
    applyTheme('system')
    expect(html().hasAttribute('data-theme')).toBe(false)
  })
})

describe('initTheme', () => {
  it('applies the stored choice before the first paint', () => {
    localStorage.setItem(KEY, 'dark')
    initTheme()
    expect(html().getAttribute('data-theme')).toBe('dark')
  })

  it('follows the system when nothing, or something unknown, is stored', () => {
    html().setAttribute('data-theme', 'light')
    initTheme()
    expect(html().hasAttribute('data-theme')).toBe(false)
    localStorage.setItem(KEY, 'purple')
    initTheme()
    expect(html().hasAttribute('data-theme')).toBe(false)
  })
})

describe('useTheme', () => {
  it('starts from the stored choice', () => {
    localStorage.setItem(KEY, 'light')
    const { result } = renderHook(() => useTheme())
    expect(result.current[0]).toBe('light')
    expect(html().getAttribute('data-theme')).toBe('light')
  })

  it('applies and remembers a new choice; system forgets it', () => {
    const { result } = renderHook(() => useTheme())
    expect(result.current[0]).toBe('system')
    act(() => result.current[1]('dark'))
    expect(result.current[0]).toBe('dark')
    expect(html().getAttribute('data-theme')).toBe('dark')
    expect(localStorage.getItem(KEY)).toBe('dark')
    act(() => result.current[1]('system'))
    expect(html().hasAttribute('data-theme')).toBe(false)
    expect(localStorage.getItem(KEY)).toBeNull()
  })

  it('still works for this visit when storage is blocked', () => {
    localStorage.setItem(KEY, 'light') // present, but unreadable once storage is blocked
    const blocked = () => { throw new DOMException('blocked', 'SecurityError') }
    vi.stubGlobal('localStorage', { getItem: blocked, setItem: blocked, removeItem: blocked, clear: blocked })
    const { result } = renderHook(() => useTheme())
    expect(result.current[0]).toBe('system')
    act(() => result.current[1]('dark'))
    expect(html().getAttribute('data-theme')).toBe('dark')
  })
})

describe('saving the theme to an account', () => {
  it('a choice made on screen goes to the saver; one that came from the server does not', () => {
    const saved: string[] = []
    const stop = setThemeSaver((c) => saved.push(c))
    const { result } = renderHook(() => useTheme())
    act(() => result.current[1]('dark'))
    expect(saved).toEqual(['dark'])
    act(() => setTheme('light', { save: false }))
    expect(saved).toEqual(['dark'])
    expect(result.current[0]).toBe('light')               // every switch on screen follows
    expect(html().getAttribute('data-theme')).toBe('light')
    stop()
    act(() => result.current[1]('system'))
    expect(saved).toEqual(['dark'])
  })
})
