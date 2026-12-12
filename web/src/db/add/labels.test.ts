// Check messages and file errors in the form's own words: rows counted from 1, fields named as the form names them,
// no HTTP codes or Python error text as the headline.
import { describe, expect, it } from 'vitest'
import { ApiError } from '../../api/client'
import { errorTitle } from '../../lib/errors'
import { fileError, plainMessage } from './labels'

const msg = (check: string, message: string) => plainMessage({ check, passed: false, message } as Parameters<typeof plainMessage>[0])

describe('plainMessage', () => {
  it('numbers grid rows from 1, as the form does, and names the field as the form does', () => {
    expect(msg('range', 'state_year row 0: ef_production 2.0 kg CO2/kWh outside 0-1.5'))
      .toBe('Row 1: per kWh generated 2.0 kg CO2/kWh outside 0-1.5')
    expect(msg('unique_id', 'state_year row 1: MH 2030 baseline already in the grid layer'))
      .toBe('Row 2: MH 2030 baseline already in the grid layer')
  })

  it('numbers parts and inputs or outputs from 1', () => {
    expect(msg('completeness', 'bom line 0 (battery-pack/nmc-cell): battery-pack lines need a battery_id (Battery Pack Aadhaar)'))
      .toBe('Part 1 (battery-pack/nmc-cell): battery-pack lines need a battery id (Battery Pack Aadhaar)')
    expect(msg('reference', 'process p.x exchange 1 (steel): unknown flow')).toBe('process p.x, input or output 2 (steel): unknown flow')
  })

  it('leaves ids that only contain a field name alone', () => {
    expect(msg('reference', 'process my_ef_production_x: unknown reference flow f')).toBe('process my_ef_production_x: unknown reference flow f')
  })

  it('keeps schema messages 1-based and uses the form field names there too', () => {
    expect(msg('schema', "state_year/1: 'ef_production' is a required property")).toBe('row 2: per kWh generated is missing')
    expect(msg('schema', "processes/0/exchanges/2: 'amount' is a required property")).toBe('process, input or output 3: amount is missing')
  })
})

describe('fileError', () => {
  const e422 = (m: string) => new ApiError(422, m)

  it('turns an empty needed cell (a bare KeyError) into a plain sentence', () => {
    const r = fileError(e422("could not read the template: 'year'"), 'process', 5e6)!
    expect(r.title).toBe('Something needed is empty in the file.')
    expect(r.text).toContain('“year”')
    expect(r.text).not.toMatch(/422|KeyError/)
  })

  it('says when the workbook is the template for another kind', () => {
    const r = fileError(e422("could not read the template: 'Worksheet state_year does not exist.'"), 'grid', 5e6)!
    expect(r.title).toBe('This file is not the right template.')
    expect(r.text).toContain('grid factors')
  })

  it('explains numbers that are not numbers, broken JSON, and the size limit', () => {
    expect(fileError(e422("could not read the template: could not convert string to float: 'abc'"), 'bom', 5e6)!.text).toContain('“abc” is not a number')
    expect(fileError(e422('could not read the template: Expecting value: line 1 column 1 (char 0)'), 'bom', 5e6)!.text).toContain('not valid JSON')
    expect(fileError(new ApiError(413, 'the file is larger than 5 MB'), 'bom', 5e6)!.text).toContain('up to 5 MB')
  })

  it('keeps the server words for its own plain messages, and ignores other errors', () => {
    expect(fileError(e422('could not read the template: vehicle sheet: exactly one vehicle per template, found 2'), 'bom', 5e6)!.text)
      .toBe('vehicle sheet: exactly one vehicle per template, found 2')
    expect(fileError(new ApiError(503, 'no database'), 'bom', 5e6)).toBeNull()
    expect(fileError(new TypeError('Failed to fetch'), 'bom', 5e6)).toBeNull()
  })
})

describe('errorTitle', () => {
  it('never shows an HTTP code', () => {
    for (const s of [400, 401, 403, 404, 413, 422, 429, 500, 502, 503]) expect(errorTitle(new ApiError(s, 'x'))).not.toMatch(/\d{3}/)
    expect(errorTitle(new TypeError('Failed to fetch'))).toBe('Cannot reach the server.')
  })
})
