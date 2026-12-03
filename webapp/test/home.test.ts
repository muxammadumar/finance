import { describe, expect, it } from 'vitest'
import type { BudgetStatus, SafeToSpend } from '../app/types/finance'
import { attentionItems, monthFromQuery, safeToSpendLine, UNCATEGORIZED } from '../app/utils/home'

function safe(overrides: Partial<SafeToSpend>): SafeToSpend {
  return { status: 'ok', left: 2_900_000, days_left: 29, per_day: 100_000, ...overrides }
}

function budget(category: string, spent: number, limit: number): BudgetStatus {
  return { category, limit, spent, left: limit - spent, used: spent / limit, projected: null }
}

describe('safeToSpendLine', () => {
  it('gives the daily figure and what it comes from', () => {
    expect(safeToSpendLine(safe({}))).toEqual({ figure: '100k', note: '2.9m left for 29 days' })
  })

  it('says when today is the last day', () => {
    expect(safeToSpendLine(safe({ left: 600_000, days_left: 1, per_day: 600_000 })))
      .toEqual({ figure: '600k', note: 'Last day of the month' })
  })

  it('gives a plain sentence instead of a figure without income', () => {
    expect(safeToSpendLine(safe({ status: 'no_income', left: -250_000, per_day: null })))
      .toEqual({ figure: null, note: 'No income this month yet, so no daily figure.' })
  })

  it('gives a plain sentence instead of a negative figure when nothing is left', () => {
    expect(safeToSpendLine(safe({ status: 'spent', left: -1_000_000, per_day: null })))
      .toEqual({ figure: null, note: 'Spending has used up this month’s income.' })
  })
})

describe('attentionItems', () => {
  const none = { count: 0, latest_month: null }

  it('is empty when nothing waits', () => {
    expect(attentionItems(none, [budget('Taxi', 50_000, 60_000)])).toEqual([])
  })

  it('counts payments without a category and opens History filtered to them', () => {
    const items = attentionItems({ count: 3, latest_month: '2026-11' }, [])

    expect(items).toEqual([{
      key: 'uncategorized',
      label: '3 payments to file',
      to: { path: '/transactions', query: { category: UNCATEGORIZED, month: '2026-11' } },
    }])
  })

  it('says one payment in the singular', () => {
    expect(attentionItems({ count: 1, latest_month: '2026-12' }, [])[0]!.label).toBe('1 payment to file')
  })

  it('names the one budget that is passed', () => {
    const items = attentionItems(none, [budget('Taxi', 70_000, 60_000), budget('Groceries', 100, 1_000)])

    expect(items).toEqual([{ key: 'budgets', label: 'Taxi over budget', to: { path: '/stats' } }])
  })

  it('counts several passed budgets', () => {
    const items = attentionItems(none, [budget('Taxi', 70_000, 60_000), budget('Food & Cafes', 3_000_000, 2_500_000)])

    expect(items[0]!.label).toBe('2 budgets over')
  })

  it('does not count a budget spent exactly to its limit', () => {
    expect(attentionItems(none, [budget('Taxi', 60_000, 60_000)])).toEqual([])
  })

  it('lists payments before budgets', () => {
    const items = attentionItems({ count: 2, latest_month: '2026-12' }, [budget('Taxi', 70_000, 60_000)])

    expect(items.map((i) => i.key)).toEqual(['uncategorized', 'budgets'])
  })
})

describe('monthFromQuery', () => {
  it('accepts a YYYY-MM month', () => {
    expect(monthFromQuery('2026-11')).toBe('2026-11')
  })

  it.each([undefined, null, '', '2026-13', '2026-1', 'november', ['2026-11']])('ignores %j', (value) => {
    expect(monthFromQuery(value)).toBeNull()
  })
})
