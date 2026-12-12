// @vitest-environment jsdom
// Numbers and words of the database charts: grouped numbers, an en dash for a missing value, plain column names,
// and tooltips that never parse database text as HTML.
import { describe, expect, it } from 'vitest'
import { columnLabel, fmtCell, fmtValue, keyText, tickText, tip } from './chartText'

describe('chartText', () => {
  it('formats measured values for people', () => {
    expect(fmtValue(1234567)).toBe('12,34,567')
    expect(fmtValue(null)).toBe('–')
    expect(fmtValue(Number.NaN)).toBe('–')
    expect(fmtCell(1252.699999999999)).toBe('1,252.7')
    expect(tickText(50000)(12345)).toBe('12.3K')
    expect(tickText(5000)(1234)).toBe('1,234')
  })

  it('names keys and columns in plain words', () => {
    expect(keyText(null)).toBe('No value')
    expect(keyText('')).toBe('No value')
    expect(keyText(true)).toBe('Yes')
    expect(columnLabel('dqi_reliability')).toBe('Reliability score')
    expect(columnLabel('process_id')).toBe('Process')
    expect(columnLabel('reference_unit')).toBe('Reference unit')
  })

  it('puts database text into a tooltip as text, not HTML', () => {
    const box = tip('<img src=x onerror=alert(1)>', [{ name: '<b>x</b>', value: '1' }])
    expect(box.querySelector('img')).toBeNull()
    expect(box.querySelector('b')).toBeNull()
    expect(box.textContent).toContain('<img src=x onerror=alert(1)>')
  })
})
