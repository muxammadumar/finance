import { describe, expect, it } from 'vitest'
import {
  currentMonth,
  dateLabel,
  dayLabel,
  formatCompact,
  formatMoney,
  formatWhen,
  groupByDay,
  monthLabel,
  nowTimestamp,
  parseAmount,
  shiftMonth,
} from '../app/utils/money'

describe('formatMoney', () => {
  it('groups thousands and keeps two decimals', () => {
    expect(formatMoney(14100000.8, 'UZS')).toBe('14,100,000.80 UZS')
  })

  it('drops .00 from whole amounts', () => {
    expect(formatMoney(359000, 'UZS')).toBe('359,000 UZS')
  })

  it('adds a sign when asked', () => {
    expect(formatMoney(2500, 'UZS', { signed: true, type: 'debit' })).toBe('−2,500 UZS')
    expect(formatMoney(1700.5, 'UZS', { signed: true, type: 'credit' })).toBe('+1,700.50 UZS')
  })

  it('never shows a minus for negative input unless signed', () => {
    expect(formatMoney(-50000, 'USD')).toBe('50,000 USD')
  })
})

describe('formatWhen', () => {
  const now = new Date(2026, 11, 3, 9, 30)

  it('names today and yesterday', () => {
    expect(formatWhen('2026-12-03 12:00', now)).toBe('Today, 12:00')
    expect(formatWhen('2026-12-02 08:05', now)).toBe('Yesterday, 08:05')
  })

  it('gives day and month within the year', () => {
    expect(formatWhen('2026-11-14 19:40', now)).toBe('14 November, 19:40')
  })

  it('adds the year for another year', () => {
    expect(formatWhen('2025-12-31 23:59', now)).toBe('31 December 2025, 23:59')
  })
})

describe('formatCompact', () => {
  it.each([
    [850, 'UZS', '850'],
    [9900, 'UZS', '9.9k'],
    [45000, 'UZS', '45k'],
    [23500, 'UZS', '23.5k'],
    [737440, 'UZS', '737.4k'],
    [3612667.66, 'UZS', '3.61m'],
    [14100000.8, 'UZS', '14.1m'],
    [800, 'USD', '$800'],
    [20.5, 'USD', '$20.50'],
    [0, 'UZS', '0'],
  ])('%s %s -> %s', (amount, currency, expected) => {
    expect(formatCompact(amount, currency)).toBe(expected)
  })

  it('signs by direction', () => {
    expect(formatCompact(23500, 'UZS', { signed: true, type: 'debit' })).toBe('−23.5k')
    expect(formatCompact(530000, 'UZS', { signed: true, type: 'credit' })).toBe('+530k')
  })

  it('drops the minus of a negative amount unless signed', () => {
    expect(formatCompact(-50000, 'UZS')).toBe('50k')
  })
})

describe('months', () => {
  it('formats the current month from a date', () => {
    expect(currentMonth(new Date(2026, 11, 2))).toBe('2026-12')
  })

  it('moves across year boundaries', () => {
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect(shiftMonth('2026-01', -1)).toBe('2025-12')
  })

  it('labels a month', () => {
    expect(monthLabel('2026-12')).toBe('December 2026')
  })
})

describe('days', () => {
  const today = new Date(2026, 11, 2, 21, 0)

  it('labels today, yesterday and older days', () => {
    expect(dayLabel('2026-12-02', today)).toBe('Today')
    expect(dayLabel('2026-12-01', today)).toBe('Yesterday')
    expect(dayLabel('2026-11-28', today)).toBe('28 November')
  })

  it('groups transactions by day keeping order', () => {
    const groups = groupByDay([
      { id: 3, timestamp: '2026-12-02 20:15' },
      { id: 2, timestamp: '2026-12-02 12:11' },
      { id: 1, timestamp: '2026-12-01 17:04' },
    ])

    expect(groups.map((g) => [g.day, g.items.map((t) => t.id)])).toEqual([
      ['2026-12-02', [3, 2]],
      ['2026-12-01', [1]],
    ])
  })

  it('formats a timestamp like the backend', () => {
    expect(nowTimestamp(new Date(2026, 11, 2, 9, 5))).toBe('2026-12-02 09:05')
  })
})

describe('parseAmount', () => {
  it.each([
    ['45000', 45000],
    ['45 000', 45000],
    ['45k', 45000],
    ['1.2m', 1200000],
    ['1,5', 1.5],
    ['20.50', 20.5],
  ])('reads %s', (input, expected) => {
    expect(parseAmount(input)).toBe(expected)
  })

  it.each(['', 'abc', '-5', '0'])('rejects %s', (input) => {
    expect(parseAmount(input)).toBeNull()
  })
})

describe('dateLabel', () => {
  it('names the day and month', () => {
    expect(dateLabel('2027-01-14')).toBe('14 January')
    expect(dateLabel('2026-12-03')).toBe('3 December')
  })
})
