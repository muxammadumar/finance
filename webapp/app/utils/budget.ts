// Budgets on the Stats tab and in BudgetSheet. Pure functions, auto-imported by Nuxt.
import type { BudgetStatus } from '~/types/finance'
import { formatCompact, parseAmount } from './money'

// Expense buttons that are never spending (debts, own transfers) or only open
// a custom name ("Other"), so a budget on them would never fill.
const NOT_BUDGETED = new Set(['Lent money', 'Debt repayment', 'Transfer', 'Other'])

export interface BudgetBar {
  /** Fill, 0 to 100. */
  width: number
  /** Over the limit: the only time the bar turns destructive. */
  over: boolean
  /** "500k of 2m" */
  amounts: string
  /** "1.5m left", "300k over", or "1.3m left, 3.1m at this pace". */
  note: string
  /** The month at this pace would pass the limit. */
  paced: boolean
}

export function budgetBar(b: BudgetStatus): BudgetBar {
  const over = b.spent > b.limit
  const paced = !over && b.projected !== null && b.projected > b.limit
  let note: string
  if (over) note = `${formatCompact(b.spent - b.limit, 'UZS')} over`
  else if (b.left <= 0) note = 'nothing left'
  else note = `${formatCompact(b.left, 'UZS')} left`
  if (paced) note += `, ${formatCompact(b.projected!, 'UZS')} at this pace`
  return {
    width: Math.min(1, Math.max(0, b.used)) * 100,
    over,
    amounts: `${formatCompact(b.spent, 'UZS')} of ${formatCompact(b.limit, 'UZS')}`,
    note,
    paced,
  }
}

/** Categories offered in the sheet: spending ones, then custom ones that have a budget. */
export function budgetCategories(expense: readonly string[], budgets: readonly BudgetStatus[]): string[] {
  const names = expense.filter((name) => !NOT_BUDGETED.has(name))
  return [...names, ...budgets.map((b) => b.category).filter((name) => !names.includes(name))]
}

export interface BudgetChange {
  category: string
  /** null removes the budget. */
  amount: number | null
}

/** What the sheet's fields change against the saved limits; unreadable fields are listed apart. */
export function budgetChanges(
  current: Readonly<Record<string, number>>,
  inputs: Readonly<Record<string, string>>,
): { changes: BudgetChange[], invalid: string[] } {
  const changes: BudgetChange[] = []
  const invalid: string[] = []
  for (const [category, text] of Object.entries(inputs)) {
    const amount = text.trim() === '' ? null : parseAmount(text)
    if (text.trim() !== '' && amount === null) {
      invalid.push(category)
    } else if (amount !== (current[category] ?? null)) {
      changes.push({ category, amount })
    }
  }
  return { changes, invalid }
}
