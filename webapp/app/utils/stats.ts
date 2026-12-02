// Wording for the Stats tab. Pure functions, auto-imported by Nuxt.
import { formatCompact } from './money'

/** "+12% vs last month"; empty when there is no last month to compare with. */
export function changeLabel(current: number, last: number | null, against = 'last month'): string {
  if (last === null) return ''
  if (last === 0) return current > 0 ? 'new this month' : ''
  if (current === 0) return `none this month, ${formatCompact(last, 'UZS')} in ${against}`
  const percent = Math.round(((current - last) / last) * 100)
  if (percent === 0) return `same as ${against}`
  return `${percent > 0 ? '+' : '−'}${Math.abs(percent)}% vs ${against}`
}

/** "saved 60%" from a savings rate (0.6), "overspent by 25%" below zero. */
export function savedLabel(rate: number | null): string {
  if (rate === null) return 'no income yet'
  const percent = Math.round(Math.abs(rate) * 100)
  return rate < 0 ? `overspent by ${percent}%` : `saved ${percent}%`
}
