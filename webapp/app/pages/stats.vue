<script setup lang="ts">
// Stats: looking back. Net worth now, this month's pace, six months of income
// against spending, categories against last month, where the money went.
// Sections fill in as months pass; nothing before the first data is shown as zero.
const month = useState('month', () => currentMonth())
const finance = useFinance()
const { data: loaded, error, status } = useAsyncData('stats', () => finance.stats(month.value), { watch: [month] })
// Only the figures of the month in the title; while another loads, the skeleton shows.
const stats = computed(() => (loaded.value?.month === month.value ? loaded.value : undefined))

const monthName = (m: string) => monthLabel(m).split(' ')[0] ?? m
const isCurrent = computed(() => month.value === currentMonth())

const worth = computed(() => stats.value?.net_worth)
const worthFigure = computed(() => {
  const w = worth.value
  if (!w) return ''
  if (w.total !== null) return formatCompact(w.total, 'UZS')
  return `${formatCompact(w.cards + w.cash_uzs, 'UZS')} + ${formatCompact(w.usd, 'USD')}`
})
const worthParts = computed(() => {
  const w = worth.value
  if (!w) return ''
  const parts = [`cards ${formatCompact(w.cards, 'UZS')}`, `cash ${formatCompact(w.cash_uzs, 'UZS')}`]
  if (w.usd) {
    parts.push(w.rate !== null && w.rate_date
      ? `${formatCompact(w.usd, 'USD')} at ${formatMoney(w.rate, 'UZS')} (Central Bank, ${dayLabel(w.rate_date)})`
      : `${formatCompact(w.usd, 'USD')} (no rate yet)`)
  }
  return parts.join(' · ')
})

/** Latest month first; bars share one scale across all months. */
const flows = computed(() => {
  const rows = stats.value?.flows ?? []
  const max = Math.max(1, ...rows.flatMap((f) => [f.income, f.spending]))
  return [...rows].reverse().map((f) => ({
    ...f,
    incomeWidth: (f.income / max) * 100,
    spendingWidth: (f.spending / max) * 100,
    isShown: f.month === month.value,
  }))
})

const comparedWith = computed(() => {
  const days = stats.value?.categories.compared_days
  return days ? `the first ${days} ${days === 1 ? 'day' : 'days'} of last month` : 'last month'
})
const categories = computed(() => {
  const rows = stats.value?.categories.rows ?? []
  const max = Math.max(1, ...rows.map((r) => r.this))
  return rows.map((r) => ({ ...r, width: (r.this / max) * 100, change: changeLabel(r.this, r.last, comparedWith.value) }))
})

const merchants = computed(() => {
  const rows = stats.value?.merchants ?? []
  const max = Math.max(1, ...rows.map((r) => r.total))
  return rows.map((r) => ({ ...r, width: (r.total / max) * 100 }))
})
</script>

<template>
  <div class="pt-4">
    <header class="mb-5 flex items-center justify-between px-5">
      <div>
        <h1 class="text-[24px] font-semibold tracking-[-0.02em]">Stats</h1>
        <p class="text-[14px] text-muted">{{ monthLabel(month) }}</p>
      </div>
      <MonthSwitcher v-model="month" />
    </header>

    <p v-if="error" class="mx-5 mb-4 text-[14px] text-tg-destructive">{{ apiError(error) }}</p>

    <template v-if="stats">
      <section class="mx-4 mb-6 rounded-[var(--radius-card)] bg-tg-section px-4 py-4">
        <h2 class="text-[13px] font-normal text-muted">Net worth now</h2>
        <div class="num mt-0.5 text-[34px] font-bold leading-tight tracking-[-0.02em]">{{ worthFigure }}</div>
        <p class="num mt-1 text-[14px] text-muted">{{ worthParts }}</p>
      </section>

      <AppSection :title="isCurrent ? 'This month so far' : `${monthName(month)} per day`">
        <div class="grid grid-cols-2">
          <div class="px-4 py-3">
            <div class="text-[13px] text-muted">Per day</div>
            <div class="num text-[20px] font-semibold">{{ formatCompact(stats.pace.average_daily, 'UZS') }}</div>
            <div class="text-[13px] text-muted">over {{ stats.pace.days }} {{ stats.pace.days === 1 ? 'day' : 'days' }}</div>
          </div>
          <div v-if="isCurrent" class="border-l border-tg-separator px-4 py-3">
            <div class="text-[13px] text-muted">Month at this pace</div>
            <template v-if="stats.pace.projected !== null">
              <div class="num text-[20px] font-semibold">{{ formatCompact(stats.pace.projected, 'UZS') }}</div>
              <div class="text-[13px] text-muted">if every day stays like this</div>
            </template>
            <div v-else class="pt-1 text-[14px] text-muted">Shown from day 7, when it means something</div>
          </div>
        </div>
      </AppSection>

      <AppSection title="Income and spending" :footer="flows.length < 2 ? 'Months add up here as they pass, up to six.' : undefined">
        <div class="flex gap-4 px-4 pt-3 text-[13px] text-muted" aria-hidden="true">
          <span class="flex items-center gap-1.5"><span class="h-[6px] w-3 rounded-full bg-muted/40" />Income</span>
          <span class="flex items-center gap-1.5"><span class="h-[6px] w-3 rounded-full bg-ink" />Spending</span>
        </div>
        <div v-for="f in flows" :key="f.month" class="border-b border-tg-separator px-4 py-3 last:border-0">
          <div class="flex items-baseline justify-between gap-3">
            <span class="text-[15px]" :class="f.isShown ? 'font-semibold' : ''">{{ monthName(f.month) }}</span>
            <span class="num text-[15px] font-semibold" :class="f.net > 0 ? 'text-income' : ''">
              {{ formatCompact(f.net, 'UZS', { signed: true, type: f.net < 0 ? 'debit' : 'credit' }) }}
            </span>
          </div>
          <div class="mt-2 space-y-1" aria-hidden="true">
            <div class="h-[6px] rounded-full bg-muted/40" :style="{ width: `${f.incomeWidth}%` }" />
            <div class="h-[6px] rounded-full" :class="f.isShown ? 'bg-hue' : 'bg-ink'" :style="{ width: `${f.spendingWidth}%` }" />
          </div>
          <div class="num mt-1.5 text-[13px] text-muted">
            in {{ formatCompact(f.income, 'UZS') }} · out {{ formatCompact(f.spending, 'UZS') }} · {{ savedLabel(f.savings_rate) }}
          </div>
        </div>
        <p v-if="flows.length === 0" class="px-4 py-4 text-[14px] text-muted">Nothing recorded yet.</p>
      </AppSection>

      <AppSection title="By category" :footer="stats.categories.has_last ? undefined : 'Comparison with the month before starts once there is one.'">
        <p v-if="categories.length === 0" class="px-4 py-4 text-[14px] text-muted">No spending this month.</p>
        <NuxtLink v-for="c in categories" :key="c.category" :to="{ path: '/transactions', query: { category: c.category } }"
                  class="block px-4 py-2.5 active:bg-fill">
          <div class="flex items-baseline justify-between gap-3">
            <span class="truncate text-[15px]">{{ c.category }}</span>
            <span class="num shrink-0 text-[15px] font-semibold">{{ formatCompact(c.this, 'UZS') }}</span>
          </div>
          <div v-if="c.change" class="text-[13px] text-muted">{{ c.change }}</div>
          <div class="mt-1.5 h-[3px] rounded-full bg-fill" aria-hidden="true">
            <div class="h-[3px] rounded-full bg-ink" :style="{ width: `${c.width}%` }" />
          </div>
        </NuxtLink>
      </AppSection>

      <AppSection title="Top places">
        <p v-if="merchants.length === 0" class="px-4 py-4 text-[14px] text-muted">No spending this month.</p>
        <ol>
          <li v-for="m in merchants" :key="m.merchant" class="px-4 py-2.5">
            <div class="flex items-baseline justify-between gap-3">
              <span class="truncate text-[15px]">{{ m.merchant }}</span>
              <span class="num shrink-0 text-[15px] font-semibold">{{ formatCompact(m.total, 'UZS') }}</span>
            </div>
            <div class="text-[13px] text-muted">{{ m.count }} {{ m.count === 1 ? 'payment' : 'payments' }}</div>
            <div class="mt-1.5 h-[3px] rounded-full bg-fill" aria-hidden="true">
              <div class="h-[3px] rounded-full bg-ink" :style="{ width: `${m.width}%` }" />
            </div>
          </li>
        </ol>
      </AppSection>
    </template>

    <div v-else-if="status === 'pending'" class="mx-4 h-[230px] rounded-[var(--radius-card)] bg-tg-section" role="status" aria-label="Loading" />
  </div>
</template>
