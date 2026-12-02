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

export interface Summary {
  year: number
  month_number: number
  month: Record<string, CurrencyMonth>
  /** UZS spending per day of the month, index 0 = the 1st. */
  daily: number[]
  balances: Balance[]
  debts: DebtBalance[]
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
