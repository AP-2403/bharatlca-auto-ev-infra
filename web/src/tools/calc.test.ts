// The Calculator's request helpers: waiting can be cancelled, a busy engine's "wait N seconds" is read, and many
// small calculations go out a few at a time.
import { describe, expect, it } from 'vitest'
import { ApiError } from '../api/client'
import { pause, pool, retryAfter } from './calc'
import { massIn, scaleOf, tenTo } from './words'

describe('calc helpers', () => {
  it('pause stops at once when the person moves on', async () => {
    const ctl = new AbortController()
    const p = pause(10_000, ctl.signal)
    ctl.abort()
    await expect(p).rejects.toMatchObject({ name: 'AbortError' })
  })

  it('reads the wait from a 429, and nothing from other failures', () => {
    expect(retryAfter(new ApiError(429, 'Busy.', { retry_after: 17 }))).toBe(17)
    expect(retryAfter(new ApiError(429, 'Busy.', {}))).toBe(5)
    expect(retryAfter(new ApiError(500, 'Broken.'))).toBeNull()
    expect(retryAfter(new Error('offline'))).toBeNull()
  })

  it('pool keeps at most `size` jobs in flight, keeps the order, and counts', async () => {
    let now = 0, most = 0
    const counts: number[] = []
    const jobs = Array.from({ length: 10 }, (_, i) => async () => {
      now++; most = Math.max(most, now)
      await new Promise((r) => setTimeout(r, 1 + (i % 3)))
      now--
      return i * 2
    })
    expect(await pool(jobs, 3, (n) => counts.push(n))).toEqual([0, 2, 4, 6, 8, 10, 12, 14, 16, 18])
    expect(most).toBe(3)
    expect(counts).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
  })

  it('pool starts no new job after one has failed', async () => {
    let started = 0
    const jobs = Array.from({ length: 20 }, (_, i) => async () => {
      started++
      await new Promise((r) => setTimeout(r, 2))
      if (i === 0) throw new Error('too many requests')
      return i
    })
    await expect(pool(jobs, 3)).rejects.toThrow('too many requests')
    await new Promise((r) => setTimeout(r, 30))   // give any worker still running the time to start more
    expect(started).toBeLessThanOrEqual(5)        // the three first ones, and at most one more each already on its way
  })

  it('small numbers get a readable power of ten and mass unit', () => {
    expect(scaleOf([2.95e-8, 1e-8])).toBe(-9)
    expect(scaleOf([12, 0.5])).toBe(0)
    expect(scaleOf([3e6])).toBe(6)
    expect(tenTo(-9)).toBe('10⁻⁹')
    expect(massIn(0.0042)).toEqual([4.2, 'g'])
    expect(massIn(0.00001)[1]).toBe('mg')
  })
})
