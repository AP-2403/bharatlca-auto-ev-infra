// In-app addresses of the database explorer (/db/...). These strings end up in links and in the address bar,
// so names with spaces, slashes, '&' or '#' must survive the round trip.
import { describe, expect, it } from 'vitest'
import { filteredPath, recordPath, searchPath, tablePath } from './db'

describe('tablePath / recordPath', () => {
  it('builds plain addresses', () => {
    expect(tablePath('vehicle')).toBe('/db/t/vehicle')
    expect(recordPath('vehicle', 'CS-A-BEV')).toBe('/db/t/vehicle/CS-A-BEV')
  })

  it('encodes each segment, so a slash or # in a name stays inside its segment', () => {
    expect(tablePath('my table/x')).toBe('/db/t/my%20table%2Fx')
    expect(recordPath('exchange', 'a/b#c?d')).toBe('/db/t/exchange/a%2Fb%23c%3Fd')
    expect(decodeURIComponent(recordPath('t', 'ü & ✓').split('/').pop()!)).toBe('ü & ✓')
  })
})

describe('searchPath', () => {
  it('puts the words in ?q=, encoded', () => {
    expect(searchPath('steel')).toBe('/db/search?q=steel')
    expect(searchPath('cast iron & steel')).toBe('/db/search?q=cast+iron+%26+steel')
    expect(new URLSearchParams(searchPath('a=b#c').split('?')[1]).get('q')).toBe('a=b#c')
  })

  it('keeps an empty search valid', () => {
    expect(searchPath('')).toBe('/db/search?q=')
  })
})

describe('filteredPath', () => {
  it('is the bare table address with no filters and no search', () => {
    expect(filteredPath('vehicle', [])).toBe('/db/t/vehicle')
    expect(filteredPath('vehicle', [], '')).toBe('/db/t/vehicle')
  })

  it('repeats ?filter= once per filter, in order, and adds q', () => {
    const p = filteredPath('grid factor', ['state:eq:KA', 'year:gte:2030'], 'coal')
    expect(p.startsWith('/db/t/grid%20factor?')).toBe(true)
    const qs = new URLSearchParams(p.split('?')[1])
    expect(qs.getAll('filter')).toEqual(['state:eq:KA', 'year:gte:2030'])
    expect(qs.get('q')).toBe('coal')
  })

  it('encodes values with & and = so they cannot add parameters of their own', () => {
    const p = filteredPath('t', ['name:eq:a&q=evil'])
    const qs = new URLSearchParams(p.split('?')[1])
    expect(qs.getAll('filter')).toEqual(['name:eq:a&q=evil'])
    expect(qs.has('q')).toBe(false)
  })
})
