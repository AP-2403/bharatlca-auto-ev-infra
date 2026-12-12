// @vitest-environment jsdom
// Personal display settings in force: number format, time zone, density, and the checks on stored values.
import { afterEach, describe, expect, it } from 'vitest'
import { fmtInt, fmtWhen } from '../lib/format'
import { applyPrefs, currentPrefs, localPrefs, normalize, PREF_DEFAULTS, saveLocalPrefs } from './prefs'

afterEach(() => { applyPrefs({}); document.documentElement.removeAttribute('data-density') })

describe('prefs in force', () => {
  it('groups numbers the Indian way by default and the international way when chosen', () => {
    applyPrefs({})
    expect(fmtInt(12345678)).toBe('1,23,45,678')
    applyPrefs({ number_format: 'international' })
    expect(fmtInt(12345678)).toBe('12,345,678')
  })

  it('shows dates in the chosen time zone', () => {
    applyPrefs({ time_zone: 'UTC' })
    expect(fmtWhen('2026-12-12T23:30:00Z')).toMatch(/12 Dec 2026/)
    expect(fmtWhen('2026-12-12T23:30:00Z')).toMatch(/UTC/)
    applyPrefs({ time_zone: 'Asia/Kolkata' })
    expect(fmtWhen('2026-12-12T23:30:00Z')).toMatch(/13 Dec 2026/)            // 05:00 the next morning in India
  })

  it('puts data-density on <html> for compact and takes it away for comfortable', () => {
    applyPrefs({ density: 'compact' })
    expect(document.documentElement.getAttribute('data-density')).toBe('compact')
    applyPrefs({ density: 'comfortable' })
    expect(document.documentElement.hasAttribute('data-density')).toBe(false)
  })

  it('keeps the page size and query limit chosen', () => {
    applyPrefs({ page_size: 200, query_limit: 250 })
    expect(currentPrefs().page_size).toBe(200)
    expect(currentPrefs().query_limit).toBe(250)
  })
})

describe('normalize', () => {
  it('drops unknown keys and replaces bad values with the defaults', () => {
    expect(normalize({ page_size: 7, query_limit: 5000, theme: 'purple', start_page: 'https://evil.example', extra: 1 })).toEqual(PREF_DEFAULTS)
    expect(normalize(null)).toEqual(PREF_DEFAULTS)
    expect(normalize({ query_limit: 10, start_page: '/tools' })).toEqual({ ...PREF_DEFAULTS, query_limit: 10, start_page: '/tools' })
  })
})

describe('kept in this browser', () => {
  it('stores what a guest chose, without the theme (it has its own key)', () => {
    saveLocalPrefs({ theme: 'dark', page_size: 25 })
    expect(JSON.parse(localStorage.getItem('bharatlca.prefs')!)).toEqual({ page_size: 25 })
    expect(localPrefs()).toEqual({ page_size: 25 })
  })

  it('ignores a broken or tampered store', () => {
    localStorage.setItem('bharatlca.prefs', '{not json')
    expect(localPrefs()).toEqual({})
    localStorage.setItem('bharatlca.prefs', JSON.stringify({ page_size: 9999, density: 'compact' }))
    expect(localPrefs()).toEqual({ page_size: 50, density: 'compact' })
  })
})
