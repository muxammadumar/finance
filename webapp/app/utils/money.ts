// Formatting and parsing helpers for money, months and days. Pure functions,
// auto-imported by Nuxt; dates and times are the backend's local Tashkent
// strings ("YYYY-MM-DD HH:MM"), never converted between time zones here.

const NUMBER = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const WHOLE = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]
const MINUS = '−'

export type TxType = 'debit' | 'credit'

export interface MoneyOptions {
  signed?: boolean
  type?: TxType
}

/** Exact money: 359,000 UZS; cents only when there are some (20.50 USD). */
export function formatMoney(amount: number, currency: string, options: MoneyOptions = {}): string {
  const value = Math.abs(amount)
  const text = `${(Number.isInteger(value) ? WHOLE : NUMBER).format(value)} ${currency}`
  if (!options.signed) return text
  return `${options.type === 'debit' ? MINUS : '+'}${text}`
}

function trimZeros(text: string): string {
  return text.includes('.') ? text.replace(/\.?0+$/, '') : text
}

/**
 * Short money for the app: 45k, 737.4k, 3.61m, 14.1m; dollars as $800 / $20.50.
 * Full amounts stay available in the transaction sheet.
 */
export function formatCompact(amount: number, currency: string, options: MoneyOptions = {}): string {
  const value = Math.abs(amount)
  let text: string
  if (currency === 'USD') {
    text = `$${Number.isInteger(value) ? value.toLocaleString('en-US') : NUMBER.format(value)}`
  } else if (value >= 10_000_000) {
    text = `${trimZeros((value / 1_000_000).toFixed(1))}m`
  } else if (value >= 1_000_000) {
    text = `${trimZeros((value / 1_000_000).toFixed(2))}m`
  } else if (value >= 1_000) {
    text = `${trimZeros((value / 1_000).toFixed(1))}k`
  } else {
    text = trimZeros(value.toFixed(2))
  }
  if (currency !== 'USD' && currency !== 'UZS') text = `${text} ${currency}`
  if (!options.signed) return text
  return `${options.type === 'debit' ? MINUS : '+'}${text}`
}

function pad(n: number): string {
  return String(n).padStart(2, '0')
}

export function currentMonth(now: Date = new Date()): string {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}`
}

export function shiftMonth(month: string, delta: number): string {
  const [year, m] = month.split('-').map(Number)
  const date = new Date(year!, m! - 1 + delta, 1)
  return currentMonth(date)
}

export function monthLabel(month: string): string {
  const [year, m] = month.split('-').map(Number)
  return `${MONTHS[m! - 1]} ${year}`
}

export function nowTimestamp(now: Date = new Date()): string {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`
}

export function dayLabel(day: string, now: Date = new Date()): string {
  const today = nowTimestamp(now).slice(0, 10)
  const yesterday = nowTimestamp(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)).slice(0, 10)
  if (day === today) return 'Today'
  if (day === yesterday) return 'Yesterday'
  const [, m, d] = day.split('-').map(Number)
  return `${d} ${MONTHS[m! - 1]}`
}

/** "14 January" from "2027-01-14", without Today or Yesterday. */
export function dateLabel(day: string): string {
  const [, m, d] = day.split('-').map(Number)
  return `${d} ${MONTHS[m! - 1]}`
}

/** "Today, 12:00", "14 November, 19:40", "31 December 2025, 23:59". */
export function formatWhen(timestamp: string, now: Date = new Date()): string {
  const day = timestamp.slice(0, 10)
  const time = timestamp.slice(11, 16)
  const label = dayLabel(day, now)
  const year = Number(day.slice(0, 4))
  return `${year === now.getFullYear() ? label : `${label} ${year}`}, ${time}`
}

export interface DayGroup<T> {
  day: string
  items: T[]
}

export function groupByDay<T extends { timestamp: string }>(items: readonly T[]): DayGroup<T>[] {
  const groups: DayGroup<T>[] = []
  for (const item of items) {
    const day = item.timestamp.slice(0, 10)
    const last = groups[groups.length - 1]
    if (last && last.day === day) {
      groups[groups.length - 1] = { day, items: [...last.items, item] }
    } else {
      groups.push({ day, items: [item] })
    }
  }
  return groups
}

const SUFFIX: Record<string, number> = { k: 1_000, m: 1_000_000 }

/** "45k" -> 45000, "1.2m" -> 1200000, "45 000" -> 45000; null if not a positive amount. */
export function parseAmount(input: string): number | null {
  const clean = input.trim().toLowerCase().replace(/\s+/g, '').replace(',', '.')
  const match = /^(\d+(?:\.\d+)?)([km]?)$/.exec(clean)
  if (!match) return null
  const value = Number(match[1]) * (match[2] ? SUFFIX[match[2]]! : 1)
  return value > 0 ? Math.round(value * 100) / 100 : null
}
