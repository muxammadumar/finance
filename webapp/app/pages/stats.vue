<script setup lang="ts">
// Stats: looking back. Net worth now, this month's pace and budgets, six months
// of income against spending, categories against last month, dollars spent
// (apart, never converted), where the money went, what repeats every month.
// Sections fill in as months pass; nothing before the first data is shown as zero.
const month = useState('month', () => currentMonth())
const finance = useFinance()
const { data: loaded, error, status, refresh } = useAsyncData('stats', () => finance.stats(month.value), { watch: [month] })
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
/** Cards, cash and dollars as shares of the whole (dollars only with a rate). */
const worthSplit = computed(() => {
  const w = worth.value
  const total = w?.total ?? 0
  if (!w || total <= 0) return []
  const parts = [
    { name: 'Cards', value: w.cards, label: formatCompact(w.cards, 'UZS'), tone: 'bg-ink' },
    { name: 'Cash', value: w.cash_uzs, label: formatCompact(w.cash_uzs, 'UZS'), tone: 'bg-ink/45' },
    { name: 'Dollars', value: w.usd * (w.rate ?? 0), label: formatCompact(w.usd, 'USD'), tone: 'bg-hue' },
  ]
  return parts.filter((p) => p.value > 0).map((p) => ({ ...p, share: (p.value / total) * 100 }))
})
const rateNote = computed(() => {
  const w = worth.value
  if (!w?.usd) return ''
  return w.rate !== null && w.rate_date
    ? `$1 = ${formatMoney(w.rate, 'UZS')}, Central Bank rate (${dayLabel(w.rate_date)})`
    : 'No dollar rate yet, so dollars are shown apart'
})

const comparedWith = computed(() => {
  const days = stats.value?.categories.compared_days
  return days ? `the first ${days} ${days === 1 ? 'day' : 'days'} of last month` : 'last month'
})
const categories = computed(() => {
  const rows = stats.value?.categories.rows ?? []
  const max = Math.max(1, ...rows.flatMap((r) => [r.this, r.last ?? 0]))
  return rows.map((r) => ({
    ...r,
    width: (r.this / max) * 100,
    lastWidth: ((r.last ?? 0) / max) * 100,
    change: changeLabel(r.this, r.last, comparedWith.value),
  }))
})

const budgets = computed(() => (stats.value?.budgets ?? []).map((b) => ({ ...b, bar: budgetBar(b) })))
const budgetSheetOpen = ref(false)
async function budgetsSaved() {
  budgetSheetOpen.value = false
  await refresh()
}

const usd = computed(() => {
  const rows = stats.value?.usd.rows ?? []
  const max = Math.max(1, ...rows.map((r) => r.total))
  return rows.map((r) => ({ ...r, width: (r.total / max) * 100 }))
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
        <div v-if="worthSplit.length" class="mt-3 flex h-2 gap-[2px] overflow-hidden rounded-full" aria-hidden="true">
          <div v-for="part in worthSplit" :key="part.name" :class="part.tone" :style="{ width: `${part.share}%` }" />
        </div>
        <div v-if="worthSplit.length" class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted">
          <span v-for="part in worthSplit" :key="part.name" class="flex items-center gap-1.5">
            <span class="h-2.5 w-2.5 rounded-[2px]" :class="part.tone" aria-hidden="true" />{{ part.name }} {{ part.label }}
          </span>
        </div>
        <p v-if="worth?.usd" class="num mt-2 text-[13px] text-muted">{{ rateNote }}</p>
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
        <div class="border-t border-tg-separator px-4 pb-3 pt-4">
          <PaceChart :daily="stats.daily.this" :last="stats.daily.last" :month="month"
                     :today="isCurrent ? stats.pace.days : null" :projected="stats.pace.projected" />
        </div>
      </AppSection>

      <AppSection title="Budgets">
        <template v-if="budgets.length" #action>
          <button type="button" class="-my-3 -mr-2 min-h-11 min-w-11 px-2 text-right text-[14px] font-medium text-ink"
                  aria-label="Edit budgets" @click="budgetSheetOpen = true">Edit</button>
        </template>
        <div v-if="budgets.length === 0" class="px-4 pt-3">
          <p class="text-[14px] text-muted">A monthly limit per category, shown against what is spent.</p>
          <button type="button" class="-ml-1 min-h-11 px-1 text-[15px] font-medium text-ink" @click="budgetSheetOpen = true">
            Set a budget
          </button>
        </div>
        <ul v-else>
          <li v-for="b in budgets" :key="b.category" class="px-4 py-2.5">
            <div class="flex items-baseline justify-between gap-3">
              <span class="truncate text-[15px]">{{ b.category }}</span>
              <span class="num shrink-0 text-[15px] font-semibold">{{ b.bar.amounts }}</span>
            </div>
            <div class="num text-[13px]" :class="b.bar.over ? 'text-tg-destructive' : 'text-muted'">{{ b.bar.note }}</div>
            <div class="mt-1.5 h-[6px] rounded-full bg-fill" aria-hidden="true">
              <div class="h-[6px] rounded-full" :class="b.bar.over ? 'bg-tg-destructive' : 'bg-ink'" :style="{ width: `${b.bar.width}%` }" />
            </div>
          </li>
        </ul>
      </AppSection>

      <AppSection title="Income and spending" :footer="stats.flows.length < 2 ? 'Months add up here as they pass, up to six.' : undefined">
        <div class="px-4 pb-3 pt-4">
          <FlowChart v-if="stats.flows.length" :flows="stats.flows" :month="month" />
          <p v-else class="text-[14px] text-muted">Nothing recorded yet.</p>
        </div>
      </AppSection>

      <AppSection title="By category" :footer="stats.categories.has_last ? undefined : 'Comparison with the month before starts once there is one.'">
        <div v-if="stats.categories.has_last" class="flex gap-4 px-4 pt-3 text-[13px] text-muted" aria-hidden="true">
          <span class="flex items-center gap-1.5"><span class="h-[6px] w-3 rounded-full bg-ink" />This month</span>
          <span class="flex items-center gap-1.5"><span class="h-[6px] w-3 rounded-full bg-muted/40" />{{ comparedWith === 'last month' ? 'Last month' : 'Same days last month' }}</span>
        </div>
        <p v-if="categories.length === 0" class="px-4 py-4 text-[14px] text-muted">No spending this month.</p>
        <NuxtLink v-for="c in categories" :key="c.category" :to="{ path: '/transactions', query: { category: c.category } }"
                  class="block px-4 py-2.5 active:bg-fill">
          <div class="flex items-baseline justify-between gap-3">
            <span class="truncate text-[15px]">{{ c.category }}</span>
            <span class="num shrink-0 text-[15px] font-semibold">{{ formatCompact(c.this, 'UZS') }}</span>
          </div>
          <div v-if="c.change" class="text-[13px] text-muted">{{ c.change }}</div>
          <div class="mt-1.5 space-y-[3px]" aria-hidden="true">
            <div class="h-[6px] rounded-full" :class="c.this ? 'bg-ink' : ''" :style="{ width: `${c.width}%` }" />
            <div v-if="c.last !== null" class="h-[6px] rounded-full bg-muted/40" :style="{ width: `${c.lastWidth}%` }" />
          </div>
        </NuxtLink>
      </AppSection>

      <AppSection v-if="stats.usd.total > 0" title="In dollars" footer="Dollar spending is not included in the sum figures above.">
        <div class="flex items-baseline justify-between gap-3 px-4 pt-3">
          <span class="text-[13px] text-muted">{{ isCurrent ? 'Spent this month' : `Spent in ${monthName(month)}` }}</span>
          <span class="num text-[20px] font-semibold">{{ formatCompact(stats.usd.total, 'USD') }}</span>
        </div>
        <ul class="pb-1">
          <li v-for="r in usd" :key="r.category" class="px-4 py-2.5">
            <div class="flex items-baseline justify-between gap-3">
              <span class="truncate text-[15px]">{{ r.category }}</span>
              <span class="num shrink-0 text-[15px] font-semibold">{{ formatCompact(r.total, 'USD') }}</span>
            </div>
            <div class="mt-1.5 h-[3px] rounded-full bg-fill" aria-hidden="true">
              <div class="h-[3px] rounded-full bg-ink" :style="{ width: `${r.width}%` }" />
            </div>
          </li>
        </ul>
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

      <AppSection title="Regular payments"
                  :footer="stats.regular.rows.length ? `About ${formatCompact(stats.regular.monthly_total, 'UZS')} a month together.` : undefined">
        <p v-if="stats.regular.rows.length === 0" class="px-4 py-4 text-[14px] text-muted">Shows up when a payment repeats two months in a row.</p>
        <ul>
          <li v-for="r in stats.regular.rows" :key="r.merchant" class="flex items-baseline justify-between gap-3 px-4 py-2.5">
            <div class="min-w-0">
              <div class="truncate text-[15px]">{{ r.merchant }}</div>
              <div class="text-[13px] text-muted">{{ regularLabel(r, month) }}</div>
            </div>
            <span class="num shrink-0 text-[15px] font-semibold">{{ formatCompact(r.amount, 'UZS') }}</span>
          </li>
        </ul>
      </AppSection>
    </template>

    <div v-else-if="status === 'pending'" class="mx-4 h-[230px] rounded-[var(--radius-card)] bg-tg-section" role="status" aria-label="Loading" />

    <BudgetSheet v-if="budgetSheetOpen && stats" :budgets="stats.budgets"
                 @close="budgetSheetOpen = false" @saved="budgetsSaved" />
  </div>
</template>
