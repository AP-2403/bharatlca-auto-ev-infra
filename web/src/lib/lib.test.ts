// @vitest-environment jsdom
// The one place numbers, dates and failures become words (lib/format.ts, lib/errors.ts), the shared names of codes
// (lib/labels.ts) and loading a screen's code safely (lib/loadOnce.ts).
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { applyPrefs } from '../settings/prefs'
import { errorTitle, isAbort, plainError, problem } from './errors'
import { bucketLabel, fmtBytes, fmtCompact, fmtCount, fmtDate, fmtExact, fmtInt, fmtNum, fmtPct, fmtRange, fmtSig, fmtUnit, fmtWhen, MISSING, plain } from './format'
import { labelOf, PT_LABEL, PT_SLOT, STAGE_LABEL } from './labels'
import { loadOnce } from './loadOnce'

afterEach(() => { applyPrefs(null) })

describe('format: numbers', () => {
  it('groups counts the Indian way by default and the international way when chosen in Settings', () => {
    expect(fmtInt(1234567)).toBe('12,34,567')
    expect(fmtNum(150000)).toBe('1,50,000')
    applyPrefs({ number_format: 'international' })
    expect(fmtInt(1234567)).toBe('1,234,567')
    expect(fmtNum(150000.25, 1)).toBe('150,000.3')
    expect(fmtUnit(1234567, 'km')).toBe('1,234,567\u00a0km')
  })

  it('rounds to the digits asked for, and always shows that many', () => {
    expect(fmtInt(161.6)).toBe('162')
    expect(fmtNum(161.94, 1)).toBe('161.9')
    expect(fmtNum(2, 2)).toBe('2.00')
    expect(fmtNum(0.5)).toBe('1')
    expect(fmtSig(0.0012345)).toBe('0.00123')
    expect(fmtSig(45.678)).toBe('45.7')
    expect(fmtSig(12345, 2)).toBe('12,000')
  })

  it('shortens axis ticks in the chosen number format, and keeps every decimal of a stored number', () => {
    expect([fmtCompact(12345), fmtCompact(1500000), fmtCompact(999), fmtCompact(null)]).toEqual(['12.3K', '15L', '999', '–'])
    expect([fmtExact(1234567.125), fmtExact(0.000123), fmtExact(42), fmtExact(1e-9), fmtExact(Number.NaN)]).toEqual(['12,34,567.125', '0.000123', '42', '1e-9', '–'])
    applyPrefs({ number_format: 'international' })
    expect([fmtCompact(1500000), fmtExact(1234567.125)]).toEqual(['1.5M', '1,234,567.125'])
  })

  it('shares, units, ranges and counts read as one piece', () => {
    expect(fmtPct(0.234)).toBe('23%')
    expect(fmtPct(0.2341, 1)).toBe('23.4%')
    // the space before a unit never breaks across lines
    expect(fmtUnit(162, 'g CO2e/km')).toBe('162\u00a0g CO2e/km')
    expect(fmtUnit(2.126, 't CO2e', 2)).toBe('2.13\u00a0t CO2e')
    expect(fmtRange(147, 176, 'g CO2e/km')).toBe('147–176\u00a0g CO2e/km')
    expect(fmtRange(0.1, 0.25, '', 2)).toBe('0.10–0.25')
    expect(fmtCount(1, 'row')).toBe('1 row')
    expect(fmtCount(0, 'row')).toBe('0 rows')
    expect(fmtCount(1200, 'process', 'processes')).toBe('1,200 processes')
  })

  it('shows anything missing as an en dash, never as "NaN", "null" or "undefined"', () => {
    expect(MISSING).toBe('–')
    for (const bad of [null, undefined, NaN, Infinity]) {
      expect([fmtInt(bad), fmtNum(bad, 2), fmtSig(bad), fmtPct(bad), fmtUnit(bad, 'kg'), fmtBytes(bad), fmtCount(bad, 'row')]).toEqual(Array(7).fill('–'))
    }
    expect(fmtRange(1, null, 'kg')).toBe('–')
    expect(fmtWhen(null)).toBe('–')
    expect(fmtDate('')).toBe('–')
    expect(plain(null)).toBe('–')
    expect(plain(undefined)).toBe('–')
  })

  it('sizes step from bytes to TB', () => {
    expect(fmtBytes(0)).toBe('0 bytes')
    expect(fmtBytes(1023)).toBe('1,023 bytes')
    expect(fmtBytes(1536)).toBe('1.5 KB')
    expect(fmtBytes(150 * 1024 * 1024)).toBe('150 MB')
    expect(fmtBytes(5 * 1024 ** 4)).toBe('5.0 TB')
    expect(fmtBytes(5000 * 1024 ** 4)).toBe('5,000 TB')
  })

  it('plain() gives any value as one line of text', () => {
    expect(plain(0)).toBe('0')
    expect(plain(false)).toBe('false')
    expect(plain('steel')).toBe('steel')
    expect(plain({ a: [1, 2] })).toBe('{"a":[1,2]}')
  })
})

describe('format: dates', () => {
  const MOMENT = '2026-12-12T08:35:00Z'

  it('shows a moment in the chosen time zone, 24-hour, with the zone named', () => {
    applyPrefs({ time_zone: 'Asia/Kolkata' })
    expect(fmtWhen(MOMENT)).toMatch(/^12 Dec 2026, 14:05 (IST|GMT\+5:30)$/)
    expect(fmtDate(MOMENT)).toBe('12 Dec 2026')
    applyPrefs({ time_zone: 'UTC' })
    expect(fmtWhen(MOMENT)).toMatch(/^12 Dec 2026, 08:35 UTC$/)
    expect(fmtWhen('2026-12-12T00:05:00Z')).toMatch(/^12 Dec 2026, 00:05 UTC$/)          // midnight is 00, never 24
  })

  it('the date follows the zone across midnight', () => {
    applyPrefs({ time_zone: 'Asia/Kolkata' })
    expect(fmtDate('2026-12-12T20:00:00Z')).toBe('13 Dec 2026')
    applyPrefs({ time_zone: 'UTC' })
    expect(fmtDate('2026-12-12T20:00:00Z')).toBe('12 Dec 2026')
  })

  it('with "this device’s time zone" no zone is named', () => {
    applyPrefs({ time_zone: 'local' })
    expect(fmtWhen(MOMENT)).toMatch(/^\d{1,2} Dec 2026, \d{2}:\d{2}$/)
  })

  it('text that is not a date is returned as it came', () => {
    expect(fmtWhen('yesterday')).toBe('yesterday')
    expect(fmtDate('FY 2023-24')).toBe('FY 2023-24')
  })

  it('a date bucket keeps the calendar day the API sent, whatever the viewer’s zone', () => {
    const start = '2026-04-01T00:00:00+05:30'          // 31 March in UTC and in every zone west of India
    expect(bucketLabel(start, 'year')).toBe('2026')
    expect(bucketLabel(start, 'quarter')).toBe('Q2 2026')
    expect(bucketLabel(start, 'month')).toBe('Apr 2026')
    expect(bucketLabel(start, 'week')).toBe('week of 1 Apr 2026')
    expect(bucketLabel(start, 'day')).toBe('1 Apr 2026')
    expect(bucketLabel('not a date', 'day')).toBe('not a date')
  })
})

describe('errors', () => {
  it('never shows a status code, an exception name or SQL as the message', () => {
    const p = plainError(new ApiError(500, 'psycopg.errors.SyntaxError: syntax error at or near "SELEC"', { request_id: 'r-9' }))
    expect(p).toMatchObject({ title: 'Something went wrong on the server.', text: 'Try again in a moment.', unreachable: false, status: 500 })
    expect(p.details).toBe('psycopg.errors.SyntaxError: syntax error at or near "SELEC"\nReference r-9')
    expect(problem(new ApiError(500, 'Internal Server Error'))).toBe('Something went wrong on the server. Try again in a moment.')
    expect(problem(new ApiError(400, '{"detail": "bad"}'))).toBe('That could not be done. Check what you entered and try again.')
  })

  it('uses the API’s own sentence when it was written for people', () => {
    const e = new ApiError(409, 'A source with this id already exists. Choose another id.')
    expect(plainError(e)).toMatchObject({ title: 'That clashes with something already there.', text: 'A source with this id already exists. Choose another id.' })
    expect(plainError(e).details).toBeUndefined()
    expect(problem(e)).toBe('A source with this id already exists. Choose another id.')
  })

  it.each([
    [401, 'Please sign in again.', 'Your session has ended. Sign in to carry on.'],
    [403, 'Your account cannot do this.', 'Ask an admin if you need this.'],
    [404, 'That could not be found.', 'It may have been renamed or removed.'],
    [413, 'That is too large to send.', 'Send a smaller file or fewer rows.'],
    [422, 'Some of that could not be accepted.', 'Check the values and try again.'],
    [429, 'Too many requests just now.', 'Wait a moment, then try again.'],
    [503, 'The database is not available right now.', 'Try again in a moment.'],
    [418, 'That could not be done.', 'Check what you entered and try again.'],
    [502, 'Something went wrong on the server.', 'Try again in a moment.'],
  ])('status %i reads "%s %s"', (status, title, text) => {
    const e = new ApiError(status, 'Error')
    expect(errorTitle(e)).toBe(title)
    expect(plainError(e).text).toBe(text)
  })

  it('a 401 always asks to sign in again, whatever the server said', () => {
    const e = new ApiError(401, 'Your token has expired. Request a new one.')
    expect(plainError(e).text).toBe('Your session has ended. Sign in to carry on.')
    expect(problem(e)).toBe('Please sign in again.')
  })

  it('lists which fields were refused under Details', () => {
    const e = new ApiError(422, 'Validation failed', { fields: [{ path: 'amount', message: 'must be a number' }, { path: 'unit', message: 'is required' }] })
    expect(plainError(e).details).toBe('Validation failed\namount: must be a number\nunit: is required')
    expect(problem(e)).toBe('Some of that could not be accepted. Check the values and try again.')
  })

  it('no answer at all is a connection problem, not a server fault', () => {
    expect(plainError(new TypeError('Failed to fetch'))).toEqual({
      title: 'Cannot reach the server.', text: 'Check your connection, then try again.', details: undefined, unreachable: true,
    })
    expect(plainError(new Error('socket hang up')).details).toBe('socket hang up')
    expect(plainError('??').unreachable).toBe(true)
    expect(errorTitle(new Error('x'))).toBe('Cannot reach the server.')
    expect(problem(new TypeError('Failed to fetch'))).toBe('Cannot reach the server. Check your connection, then try again.')
  })

  it('knows a request that was cancelled on purpose', () => {
    expect(isAbort(new DOMException('Aborted', 'AbortError'))).toBe(true)
    expect(isAbort(Object.assign(new Error('x'), { name: 'AbortError' }))).toBe(true)
    expect(isAbort(new DOMException('Timed out', 'TimeoutError'))).toBe(false)
    expect(isAbort(new Error('AbortError'))).toBe(false)
    expect(isAbort(null)).toBe(false)
  })
})

describe('labels', () => {
  it('names the engine’s codes, and tidies a code it does not know', () => {
    expect(labelOf(PT_LABEL, 'petrol-E20')).toBe('Petrol E20')
    expect(labelOf(STAGE_LABEL, 'components_battery')).toBe('Traction battery')
    expect(labelOf(STAGE_LABEL, 'some_new-stage')).toBe('Some new stage')
    expect(labelOf(STAGE_LABEL, null)).toBe('–')
  })

  it('gives each powertrain its own chart colour slot, and a label for each', () => {
    const slots = Object.values(PT_SLOT)
    expect(new Set(slots).size).toBe(slots.length)
    expect(slots.every((s) => s >= 1 && s <= 4)).toBe(true)
    expect(Object.keys(PT_SLOT).sort()).toEqual(Object.keys(PT_LABEL).sort())
  })
})

describe('loadOnce', () => {
  const FLAG = 'bharatlca-test-reload'
  afterEach(() => { sessionStorage.clear(); vi.restoreAllMocks() })

  it('hands back what loaded and forgets an earlier reload', async () => {
    sessionStorage.setItem(FLAG, '1')
    const reload = vi.fn()
    expect(await loadOnce(async () => 'module', FLAG, reload)).toBe('module')
    expect(sessionStorage.getItem(FLAG)).toBeNull()
    expect(reload).not.toHaveBeenCalled()
  })

  it('on the first failure reloads the page once and renders nothing in between', async () => {
    const reload = vi.fn()
    let settled = false
    void loadOnce(() => Promise.reject(new Error('chunk gone')), FLAG, reload).then(() => { settled = true }, () => { settled = true })
    await new Promise((r) => setTimeout(r, 0))
    expect(reload).toHaveBeenCalledOnce()
    expect(sessionStorage.getItem(FLAG)).toBe('1')
    expect(settled).toBe(false)
  })

  it('on the second failure hands the error to the boundary instead of reloading for ever', async () => {
    sessionStorage.setItem(FLAG, '1')
    const reload = vi.fn()
    await expect(loadOnce(() => Promise.reject(new Error('chunk gone')), FLAG, reload)).rejects.toThrow('chunk gone')
    expect(reload).not.toHaveBeenCalled()
  })

  it('without session storage it cannot remember a reload, so it does not risk a loop', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    const reload = vi.fn()
    await expect(loadOnce(() => Promise.reject(new Error('chunk gone')), FLAG, reload)).rejects.toThrow('chunk gone')
    expect(reload).not.toHaveBeenCalled()
  })
})
