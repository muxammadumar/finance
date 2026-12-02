import { describe, expect, it } from 'vitest'
import { dayAtX, niceTop } from '../app/utils/chart'

describe('niceTop', () => {
  it('rounds the largest day up to a readable tick', () => {
    expect(niceTop([120_000, 385_000, 90_000])).toBe(500_000)
    expect(niceTop([1_900_000])).toBe(2_000_000)
    expect(niceTop([2_100_000])).toBe(2_500_000)
  })

  it('keeps a scale for an empty month', () => {
    expect(niceTop([0, 0])).toBe(100_000)
    expect(niceTop([])).toBe(100_000)
  })
})

describe('dayAtX', () => {
  // 31 days across 300 units with a 2-unit gap: each slot is 300/31 wide.
  const slot = 300 / 31

  it('maps a position to the day under it, 1-based', () => {
    expect(dayAtX(0, 300, 31)).toBe(1)
    expect(dayAtX(slot * 2.5, 300, 31)).toBe(3)
    expect(dayAtX(299.9, 300, 31)).toBe(31)
  })

  it('clamps outside the plot to the first and last day', () => {
    expect(dayAtX(-20, 300, 31)).toBe(1)
    expect(dayAtX(340, 300, 31)).toBe(31)
  })
})
