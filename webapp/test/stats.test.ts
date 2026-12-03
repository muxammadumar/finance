import { describe, expect, it } from 'vitest'
import { changeLabel, regularLabel, savedLabel } from '../app/utils/stats'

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

describe('regularLabel', () => {
  const row = { merchant: 'STREAMING SERVICE', category: 'Subscriptions', amount: 89_000, day: 14, months: 2 }

  it('says when it was paid this month', () => {
    expect(regularLabel({ ...row, next_date: '2027-01-14', paid_this_month: true }, '2026-12')).toBe('paid on 14 December')
  })

  it('says when the next one is due', () => {
    expect(regularLabel({ ...row, next_date: '2026-12-14', paid_this_month: false }, '2026-12')).toBe('next around 14 December')
  })
})
