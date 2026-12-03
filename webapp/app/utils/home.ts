// Wording for the Home tab: safe to spend today and what needs attention.
// Pure functions, auto-imported by Nuxt.
import type { BudgetStatus, SafeToSpend, Uncategorized } from '~/types/finance'
import { budgetBar } from './budget'
import { formatCompact } from './money'

/** The History filter value for payments with no category (backend reports.UNCATEGORIZED). */
export const UNCATEGORIZED = 'Uncategorized'

const MONTH_PARAM = /^\d{4}-(0[1-9]|1[0-2])$/

export interface SafeLine {
  /** The daily amount; null when a sentence says why there is none. */
  figure: string | null
  note: string
}

export function safeToSpendLine(s: SafeToSpend): SafeLine {
  if (s.status === 'no_income') return { figure: null, note: 'No income this month yet, so no daily figure.' }
  if (s.status === 'spent' || s.per_day === null) return { figure: null, note: 'Spending has used up this month’s income.' }
  const note = s.days_left === 1
    ? 'Last day of the month'
    : `${formatCompact(s.left, 'UZS')} left for ${s.days_left} days`
  return { figure: formatCompact(s.per_day, 'UZS'), note }
}

export interface AttentionLink {
  path: string
  query?: Record<string, string>
}

export interface AttentionItem {
  key: 'uncategorized' | 'budgets'
  label: string
  to: AttentionLink
}

function uncategorizedItem(u: Uncategorized): AttentionItem {
  const query: Record<string, string> = { category: UNCATEGORIZED }
  return {
    key: 'uncategorized',
    label: u.count === 1 ? '1 payment to file' : `${u.count} payments to file`,
    to: { path: '/transactions', query: u.latest_month ? { ...query, month: u.latest_month } : query },
  }
}

function budgetsItem(over: readonly BudgetStatus[]): AttentionItem {
  return {
    key: 'budgets',
    label: over.length === 1 ? `${over[0]!.category} over budget` : `${over.length} budgets over`,
    to: { path: '/stats' },
  }
}

/** What waits on the user: payments to file, then budgets passed (as their bars show "over"). */
export function attentionItems(uncategorized: Uncategorized, budgets: readonly BudgetStatus[]): AttentionItem[] {
  const over = budgets.filter((b) => budgetBar(b).over)
  return [
    ...(uncategorized.count > 0 ? [uncategorizedItem(uncategorized)] : []),
    ...(over.length > 0 ? [budgetsItem(over)] : []),
  ]
}

/** A YYYY-MM month from a route query value, or null. */
export function monthFromQuery(value: unknown): string | null {
  return typeof value === 'string' && MONTH_PARAM.test(value) ? value : null
}
