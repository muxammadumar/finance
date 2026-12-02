import { describe, expect, it } from 'vitest'
import { changeLabel, savedLabel } from '../app/utils/stats'

describe('changeLabel', () => {
  it('compares with last month in whole percent', () => {
    expect(changeLabel(112_000, 100_000)).toBe('+12% vs last month')
    expect(changeLabel(92_000, 100_000)).toBe('−8% vs last month')
    expect(changeLabel(100_400, 100_000)).toBe('same as last month')
  })

  it('names categories that are new or stopped', () => {
    expect(changeLabel(50_000, 0)).toBe('new this month')
    expect(changeLabel(0, 90_000)).toBe('none this month, 90k in last month')
  })

  it('names a shorter comparison', () => {
    expect(changeLabel(150_000, 100_000, 'the first 3 days of last month')).toBe('+50% vs the first 3 days of last month')
  })

  it('says nothing without a last month', () => {
    expect(changeLabel(50_000, null)).toBe('')
  })
})

describe('savedLabel', () => {
  it('gives the savings rate', () => {
    expect(savedLabel(0.6)).toBe('saved 60%')
    expect(savedLabel(-0.25)).toBe('overspent by 25%')
  })

  it('has no rate without income', () => {
    expect(savedLabel(null)).toBe('no income yet')
  })
})
