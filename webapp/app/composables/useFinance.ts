// All server access for the app goes through here (backend/api/webapp.py).
// Every request carries Telegram's signed initData as proof of who is asking.
import type {
  Balance,
  BudgetStatus,
  Currency,
  DebtType,
  Meta,
  NewEntry,
  NewIou,
  PersonHistory,
  Share,
  Stats,
  Summary,
  Transaction,
  TransactionFilters,
  TransactionPage,
} from '~/types/finance'

function api() {
  const { initData } = useTelegram()
  return $fetch.create({
    baseURL: '/api/app',
    headers: { Authorization: `tma ${initData}` },
  })
}

/** Accounts and category lists; fetched once and shared across pages. */
export function useMeta() {
  return useAsyncData('meta', () => api()<Meta>('/meta'))
}

export function useFinance() {
  const client = api()
  return {
    summary: (month: string) => client<Summary>('/summary', { query: { month } }),
    stats: (month: string) => client<Stats>('/stats', { query: { month } }),
    transactions: (filters: TransactionFilters) =>
      client<TransactionPage>('/transactions', { query: { ...filters } }),
    updateTransaction: (id: number, patch: { category?: string | null, notes?: string | null }) =>
      client<Transaction>(`/transactions/${id}`, { method: 'PATCH', body: patch }),
    split: (id: number, shares: Share[]) =>
      client<Transaction>(`/transactions/${id}/split`, { method: 'POST', body: { shares } }),
    markDebt: (id: number, person: string, debtType: DebtType) =>
      client<Transaction>(`/transactions/${id}/debt`, { method: 'POST', body: { person, debt_type: debtType } }),
    setTransfer: (id: number, isTransfer: boolean) =>
      client<Transaction>(`/transactions/${id}/kind`, { method: 'POST', body: { kind: isTransfer ? 'transfer' : null } }),
    personHistory: (person: string) => client<PersonHistory>(`/debts/${encodeURIComponent(person)}`),
    addIou: (iou: NewIou) => client<PersonHistory>('/debts', { method: 'POST', body: iou }),
    settle: (person: string, currency: Currency) =>
      client<PersonHistory>(`/debts/${encodeURIComponent(person)}/settle`, { method: 'POST', body: { currency } }),
    setBalance: (account: string, amount: number) =>
      client<{ balances: Balance[] }>(`/balances/${encodeURIComponent(account)}`, { method: 'POST', body: { amount } }),
    /** amount in sum; null removes the budget. Returns every budget for the current month. */
    setBudget: (category: string, amount: number | null) =>
      client<BudgetStatus[]>(`/budgets/${encodeURIComponent(category)}`, { method: 'PUT', body: { amount } }),
    addEntry: (entry: NewEntry) =>
      client<{ transactions: Transaction[] }>('/entries', { method: 'POST', body: entry }),
  }
}
