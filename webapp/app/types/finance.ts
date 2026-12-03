// Shapes of the /api/app/* responses (backend/api/webapp.py).
import type { TxType } from '~/utils/money'

export type Currency = 'UZS' | 'USD'
export type DebtType = 'lent' | 'returned' | 'borrowed' | 'repaid'
export type EntryKind = 'expense' | 'income' | 'transfer' | 'exchange' | 'debt'

export interface Account {
  name: string
  label: string
  is_card: boolean
}

export interface Meta {
  accounts: Account[]
  expense_categories: string[]
  income_categories: string[]
}

export interface Transaction {
  id: number
  type: TxType
  description: string
  amount: number
  currency: string
  card: string | null
  merchant: string | null
  timestamp: string
  balance: number | null
  category: string | null
  notes: string | null
  kind: 'transfer' | 'exchange' | 'adjustment' | null
  linked_tx_id: number | null
  shared_amount: number | null
}

export interface TransactionPage {
  transactions: Transaction[]
  total: number
  page: number
  per_page: number
}

export interface TransactionFilters {
  month?: string
  card?: string
  category?: string
  type?: TxType
  q?: string
  page?: number
}

/** [category, total] as sent by the backend. */
export type CategoryTotal = [string, number]

export interface CurrencyMonth {
  income: CategoryTotal[]
  expense: CategoryTotal[]
  income_total: number
  expense_total: number
}

export interface Balance {
  account: string
  label: string
  currency: string
  amount: number | null
  as_of: string | null
}

export interface DebtBalance {
  person: string
  currency: string
  amount: number
}

/**
 * This month's UZS income less spending, per day left with today (backend stats.safe_to_spend).
 * Only "ok" has a per_day; "no_income": nothing earned yet; "spent": spending reached income.
 */
export interface SafeToSpend {
  status: 'ok' | 'no_income' | 'spent'
  left: number
  days_left: number
  per_day: number | null
}

/** Payments with no category, any month (the bot's /uncategorized). */
export interface Uncategorized {
  count: number
  /** YYYY-MM of the newest one; null when there are none. */
  latest_month: string | null
}

export interface Summary {
  year: number
  month_number: number
  month: Record<string, CurrencyMonth>
  /** UZS spending per day of the month, index 0 = the 1st. */
  daily: number[]
  balances: Balance[]
  debts: DebtBalance[]
  /** null for any month but the current one. */
  safe_to_spend: SafeToSpend | null
  /** Current month only; empty for other months. */
  budgets: BudgetStatus[]
  uncategorized: Uncategorized
}

export interface DebtEntry {
  id: number
  amount: number
  currency: string
  note: string | null
  timestamp: string
  transaction_id: number | null
}

export interface PersonHistory {
  person: string
  balance: { currency: string, amount: number }[]
  entries: DebtEntry[]
}

export interface Share {
  person: string
  amount: number
}

export interface NewEntry {
  kind: EntryKind
  amount: number
  currency: Currency
  account: string
  to_account?: string | null
  to_amount?: number | null
  to_currency?: Currency | null
  category?: string | null
  description?: string | null
  timestamp?: string | null
  person?: string | null
  direction?: 'owes_me' | 'i_owe' | null
}

export interface NewIou {
  person: string
  direction: 'owes_me' | 'i_owe'
  amount: number
  currency: Currency
  note?: string | null
}

// --- Stats tab (UZS; dollars apart, never converted except in net worth) ----

export interface MonthFlow {
  month: string
  income: number
  spending: number
  net: number
  /** net / income; null with no income that month. */
  savings_rate: number | null
}

export interface CategoryChange {
  category: string
  this: number
  /** null when last month is before the data starts. */
  last: number | null
}

export interface MerchantTotal {
  merchant: string
  total: number
  count: number
}

/** A monthly limit against this month's spending (backend/services/budgets.py). */
export interface BudgetStatus {
  category: string
  limit: number
  spent: number
  /** Below zero when over. */
  left: number
  /** spent / limit; above 1 when over. */
  used: number
  /** The month at this pace; current month from day 7 only, else null. */
  projected: number | null
}

/** A payment seen once a month for two or more months in a row (backend/services/recurring.py). */
export interface RegularPayment {
  merchant: string
  category: string | null
  amount: number
  day: number
  /** YYYY-MM-DD, a month after the latest payment. */
  next_date: string
  paid_this_month: boolean
  months: number
}

export interface Stats {
  month: string
  flows: MonthFlow[]
  /** compared_days: last month cut to this many days (a month still running). */
  categories: { has_last: boolean, compared_days: number | null, rows: CategoryChange[] }
  merchants: MerchantTotal[]
  /** UZS spending per day; last month's for comparison, null before the data starts. */
  daily: { this: number[], last: number[] | null }
  pace: { days: number, average_daily: number, projected: number | null }
  net_worth: {
    cards: number
    cash_uzs: number
    usd: number
    rate: number | null
    rate_date: string | null
    /** null when there are dollars but no rate to convert them. */
    total: number | null
  }
  budgets: BudgetStatus[]
  regular: { rows: RegularPayment[], monthly_total: number }
  /** Dollar spending, never added to the sum figures. */
  usd: { total: number, rows: { category: string, total: number }[] }
}
