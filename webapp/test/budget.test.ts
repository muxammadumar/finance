import { describe, expect, it } from 'vitest'
import type { BudgetStatus } from '../app/types/finance'
import { budgetBar, budgetCategories, budgetChanges } from '../app/utils/budget'

function budget(spent: number, limit: number, projected: number | null = null): BudgetStatus {
  return { category: 'Food & Cafes', limit, spent, left: limit - spent, used: spent / limit, projected }
}

describe('budgetBar', () => {
  it('fills by the share used, in ink', () => {
    const bar = budgetBar(budget(500_000, 2_000_000))
    expect(bar.width).toBe(25)
    expect(bar.over).toBe(false)
    expect(bar.amounts).toBe('500k of 2m')
    expect(bar.note).toBe('1.5m left')
  })

  it('caps the fill and says how far over', () => {
    const bar = budgetBar(budget(2_300_000, 2_000_000))
    expect(bar.width).toBe(100)
    expect(bar.over).toBe(true)
    expect(bar.note).toBe('300k over')
  })

  it('is not over at exactly the limit', () => {
    const bar = budgetBar(budget(2_000_000, 2_000_000))
    expect(bar.over).toBe(false)
    expect(bar.note).toBe('nothing left')
  })

  it('adds the pace only when it would go over', () => {
    expect(budgetBar(budget(700_000, 2_000_000, 3_100_000)).note).toBe('1.3m left, 3.1m at this pace')
    expect(budgetBar(budget(300_000, 2_000_000, 1_300_000)).note).toBe('1.7m left')
    expect(budgetBar(budget(2_300_000, 2_000_000, 4_000_000)).note).toBe('300k over')
  })

  it('marks where the pace lands on the bar', () => {
    expect(budgetBar(budget(700_000, 2_000_000, 3_100_000)).paced).toBe(true)
    expect(budgetBar(budget(300_000, 2_000_000, 1_300_000)).paced).toBe(false)
  })
})

describe('budgetCategories', () => {
  const expense = ['Food & Cafes', 'Taxi', 'Lent money', 'Debt repayment', 'Transfer', 'Other']

  it('lists spending categories, not debts, transfers or the custom placeholder', () => {
    expect(budgetCategories(expense, [])).toEqual(['Food & Cafes', 'Taxi'])
  })

  it('adds custom categories that already have a budget', () => {
    expect(budgetCategories(expense, [budget(0, 1), { ...budget(0, 1), category: 'Hobby' }]))
      .toEqual(['Food & Cafes', 'Taxi', 'Hobby'])
  })
})

describe('budgetChanges', () => {
  const current = { 'Food & Cafes': 2_000_000, 'Taxi': 300_000 }

  it('returns only what changed', () => {
    expect(budgetChanges(current, { 'Food & Cafes': '2m', 'Taxi': '400k', 'Health': '' })).toEqual({
      changes: [{ category: 'Taxi', amount: 400_000 }],
      invalid: [],
    })
  })

  it('treats an emptied field as removing the budget', () => {
    expect(budgetChanges(current, { 'Food & Cafes': ' ', 'Taxi': '300000' }).changes)
      .toEqual([{ category: 'Food & Cafes', amount: null }])
  })

  it('adds new budgets and flags what it cannot read', () => {
    expect(budgetChanges(current, { 'Health': '150 000', 'Gifts': 'lots' })).toEqual({
      changes: [{ category: 'Health', amount: 150_000 }],
      invalid: ['Gifts'],
    })
  })
})
