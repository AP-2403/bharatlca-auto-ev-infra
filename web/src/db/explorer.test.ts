// Click-through filters, date-bucket labels and the schema diagram's saved positions (review findings 1, 3, 4).
// Runs in plain Node: localStorage is a small in-memory stand-in, so no browser environment has to start.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { bucketLabel } from '../lib/format'
import { exactFilter, KEY_MAX_CHARS } from './read'
import { POS_KEY, posKey, readMoved, savePositions } from './schemaPositions'

describe('exactFilter: the filter a click on a group opens', () => {
  it('writes plain values as they are, and an empty key as a null filter', () => {
    expect(exactFilter('tier', 2)).toBe('tier:eq:2')
    expect(exactFilter('publisher', 'ARAI: Pune')).toBe('publisher:eq:ARAI: Pune')
    expect(exactFilter('approver', null)).toBe('approver:null')
  })

  it('writes JSON keys as JSON text, which the API compares as JSON', () => {
    expect(exactFilter('after', { b: [1, 'two'], a: null }, 'json')).toBe('after:eq:{"b":[1,"two"],"a":null}')
    expect(exactFilter('after', 'text', 'json')).toBe('after:eq:"text"')
  })

  it('offers nothing for a key the API cut short, nor for values a text filter cannot carry', () => {
    const cut = 'x'.repeat(KEY_MAX_CHARS) + '…'
    expect(exactFilter('note', 'x'.repeat(KEY_MAX_CHARS))).toBe(`note:eq:${'x'.repeat(KEY_MAX_CHARS)}`)
    expect(exactFilter('note', cut)).toBeNull()
    expect(exactFilter('after', { note: cut }, 'json')).toBeNull()
    expect(exactFilter('after', [[cut]], 'json')).toBeNull()
    expect(exactFilter('tags', ['a', 'b'], 'array')).toBeNull()
    expect(exactFilter('tags', { a: 1 })).toBeNull()
  })
})

describe('bucketLabel: date buckets are read as the calendar date the API sent (India time)', () => {
  it('keeps the day whatever the viewer’s own time zone', () => {
    expect(bucketLabel('2031-04-01T00:00:00+05:30', 'day')).toBe('1 Apr 2031')
    expect(bucketLabel('2031-04-01T00:00:00+05:30', 'month')).toBe('Apr 2031')
    expect(bucketLabel('2031-04-01T00:00:00+05:30', 'quarter')).toBe('Q2 2031')
    expect(bucketLabel('2031-01-01T00:00:00+05:30', 'year')).toBe('2031')
    expect(bucketLabel('2031-03-31T00:00:00', 'week')).toBe('week of 31 Mar 2031')
    expect(bucketLabel('not a date', 'day')).toBe('not a date')
  }, 30_000) // the first date formatting loads the locale data, which can be slow on a busy machine
})

class MemoryStorage {
  private m = new Map<string, string>()
  getItem(k: string) { return this.m.get(k) ?? null }
  setItem(k: string, v: string) { this.m.set(k, String(v)) }
  removeItem(k: string) { this.m.delete(k) }
  clear() { this.m.clear() }
}

describe('schema positions are kept per level of detail', () => {
  beforeEach(() => { vi.stubGlobal('localStorage', new MemoryStorage()) })

  it('keeps each level’s boxes apart', () => {
    savePositions('all', { process: { x: 10, y: 20 } })
    savePositions('keys', { flow: { x: 1, y: 2 } })
    expect(readMoved('all')).toEqual({ process: { x: 10, y: 20 } })
    expect(readMoved('keys')).toEqual({ flow: { x: 1, y: 2 } })
    expect(readMoved('none')).toEqual({})
    savePositions('all', {})
    expect(localStorage.getItem(posKey('all'))).toBeNull()
  })

  it('moves positions saved under the old shared key to Keys once, and to no other level', () => {
    localStorage.setItem(POS_KEY, JSON.stringify({ vehicle: { x: 5, y: 6 }, bad: { x: 'a' } }))
    expect(readMoved('all')).toEqual({})
    expect(localStorage.getItem(POS_KEY)).toBeNull()
    expect(readMoved('keys')).toEqual({ vehicle: { x: 5, y: 6 } })
  })

  it('does not let the old key overwrite positions already saved for Keys', () => {
    savePositions('keys', { flow: { x: 1, y: 2 } })
    localStorage.setItem(POS_KEY, JSON.stringify({ vehicle: { x: 5, y: 6 } }))
    expect(readMoved('keys')).toEqual({ flow: { x: 1, y: 2 } })
    expect(localStorage.getItem(POS_KEY)).toBeNull()
  })

  it('reads damaged storage as no moved boxes', () => {
    localStorage.setItem(posKey('keys'), '{not json')
    expect(readMoved('keys')).toEqual({})
  })
})
