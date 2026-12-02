<script setup lang="ts">
// Home answers: how much have I spent this month, and where is my money now?
import type { Balance } from '~/types/finance'

const month = useState('month', () => currentMonth())
const finance = useFinance()
const { data: loaded, error, status } = useAsyncData('summary', () => finance.summary(month.value), { watch: [month] })
// Only the summary of the month in the title; while another loads, the skeleton shows.
const summary = computed(() => {
  const s = loaded.value
  return s && `${s.year}-${String(s.month_number).padStart(2, '0')}` === month.value ? s : undefined
})

const TOP_CATEGORIES = 6
const DEBT_ROWS = 4

const uzs = computed(() => summary.value?.month.UZS)
const usd = computed(() => summary.value?.month.USD)
const spent = computed(() => uzs.value?.expense_total ?? 0)
const finding = computed(() => {
  const parts: string[] = []
  if (uzs.value?.income_total) parts.push(`of ${formatCompact(uzs.value.income_total, 'UZS')} income`)
  const top = uzs.value?.expense[0]
  if (top && spent.value > 0) parts.push(`${top[0]} ${Math.round((top[1] / spent.value) * 100)}%`)
  if (usd.value?.expense_total) parts.push(`+ ${formatCompact(usd.value.expense_total, 'USD')}`)
  return parts.join(' · ')
})
const categories = computed(() => {
  const rows = uzs.value?.expense.slice(0, TOP_CATEGORIES) ?? []
  const max = rows[0]?.[1] ?? 1
  return rows.map(([name, total], i) => ({ name, total, width: (total / max) * 100, lead: i === 0 }))
})
const debts = computed(() => summary.value?.debts.slice(0, DEBT_ROWS) ?? [])
const editing = ref<Balance | null>(null)

function onBalanceSaved(balances: Balance[]) {
  if (loaded.value) loaded.value = { ...loaded.value, balances }
  editing.value = null
}
</script>

<template>
  <div class="pt-4">
    <header class="mb-5 flex items-center justify-between px-5">
      <h1 class="text-[24px] font-semibold tracking-[-0.02em]">{{ monthLabel(month) }}</h1>
      <MonthSwitcher v-model="month" />
    </header>

    <p v-if="error" class="mx-5 mb-4 text-[14px] text-tg-destructive">{{ apiError(error) }}</p>

    <template v-if="summary">
      <section class="mx-4 mb-6 rounded-[var(--radius-card)] bg-tg-section px-4 pb-3 pt-4">
        <div class="text-[13px] text-muted">Spent this month</div>
        <div class="num mt-0.5 text-[34px] font-bold leading-tight tracking-[-0.02em]">{{ formatCompact(spent, 'UZS') }}</div>
        <div v-if="finding" class="mt-0.5 text-[14px] text-muted">{{ finding }}</div>
        <div class="mt-4">
          <DailyStrip :totals="summary.daily" :month="month" />
        </div>
      </section>

      <AppSection title="Where it went" :link-to="'/transactions'" link-label="History">
        <p v-if="categories.length === 0" class="px-4 py-4 text-[14px] text-muted">No spending this month yet.</p>
        <NuxtLink v-for="c in categories" :key="c.name" :to="{ path: '/transactions', query: { category: c.name } }"
                  class="block px-4 py-2.5 active:bg-fill">
          <div class="flex items-baseline justify-between gap-3">
            <span class="truncate text-[15px]">{{ c.name }}</span>
            <span class="num shrink-0 text-[15px] font-semibold">{{ formatCompact(c.total, 'UZS') }}</span>
          </div>
          <div class="mt-1.5 h-[3px] rounded-full bg-fill">
            <div class="h-[3px] rounded-full" :class="c.lead ? 'bg-ink' : 'bg-muted/50'" :style="{ width: `${c.width}%` }" />
          </div>
        </NuxtLink>
      </AppSection>

      <AppSection title="Money now" footer="Cards show the last balance the bank sent. Tap cash to set it.">
        <component :is="b.account.startsWith('***') ? 'div' : 'button'" v-for="b in summary.balances" :key="b.account"
                   class="flex min-h-[56px] w-full items-center justify-between gap-3 px-4 py-2 text-left shadow-[inset_0_-1px_0_var(--color-tg-separator)] last:shadow-none"
                   :class="b.account.startsWith('***') ? '' : 'active:bg-fill'"
                   @click="!b.account.startsWith('***') && (editing = b)">
          <div class="min-w-0">
            <div class="truncate text-[15px]">{{ b.label }}</div>
            <div class="text-[13px] text-muted">
              {{ b.account.startsWith('***') ? `${b.account}${b.as_of ? ` · ${b.as_of.slice(5, 16)}` : ''}` : 'Cash · tap to set' }}
            </div>
          </div>
          <div class="num shrink-0 text-[15px] font-semibold" :class="!b.amount ? 'font-normal text-muted' : ''">
            {{ b.amount === null ? '—' : formatCompact(b.amount, b.currency) }}
          </div>
        </component>
      </AppSection>

      <AppSection title="Debts" link-to="/debts">
        <p v-if="debts.length === 0" class="px-4 py-4 text-[14px] text-muted">Nobody owes anything.</p>
        <NuxtLink v-for="d in debts" :key="d.person + d.currency" :to="`/debts/${encodeURIComponent(d.person)}`"
                  class="flex min-h-[56px] items-center gap-3 px-4 py-2 active:bg-fill">
          <PersonAvatar :name="d.person" />
          <div class="min-w-0 flex-1">
            <div class="truncate text-[15px]">{{ d.person }}</div>
            <div class="text-[13px] text-muted">{{ d.amount > 0 ? 'owes you' : 'you owe' }}</div>
          </div>
          <div class="num text-[15px] font-semibold" :class="d.amount > 0 ? 'text-income' : ''">
            {{ formatCompact(d.amount, d.currency) }}
          </div>
        </NuxtLink>
      </AppSection>
    </template>

    <div v-else-if="status === 'pending'" class="mx-4 h-[230px] rounded-[var(--radius-card)] bg-tg-section" role="status" aria-label="Loading" />

    <CashSheet v-if="editing" :balance="editing" @close="editing = null" @saved="onBalanceSaved" />
  </div>
</template>
