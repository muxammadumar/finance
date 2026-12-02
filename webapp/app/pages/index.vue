<script setup lang="ts">
// Home: this month per currency, balances, open debts.
import type { CurrencyMonth } from '~/types/finance'

const month = useState('month', () => currentMonth())
const finance = useFinance()
const { data: summary, error, status } = useAsyncData(
  'summary',
  () => finance.summary(month.value),
  { watch: [month] },
)

const TOP_CATEGORIES = 6

function topSpending(section: CurrencyMonth) {
  const items = section.expense.slice(0, TOP_CATEGORIES)
  const max = items[0]?.[1] ?? 1
  return items.map(([name, total]) => ({ name, total, width: Math.max(4, (total / max) * 100) }))
}
</script>

<template>
  <div class="pt-2">
    <MonthSwitcher v-model="month" />

    <p v-if="error" class="mx-4 text-tg-destructive">{{ apiError(error) }}</p>
    <p v-else-if="status === 'pending' && !summary" class="mx-4 text-center text-tg-hint">Loading…</p>

    <template v-if="summary">
      <AppSection v-if="Object.keys(summary.month).length === 0">
        <p class="px-4 py-6 text-center text-tg-hint">No transactions this month.</p>
      </AppSection>

      <AppSection
        v-for="(section, currency) in summary.month"
        :key="currency"
        :title="String(currency)"
        footer="Transfers, exchanges and debts are not counted."
      >
        <div class="grid grid-cols-3 divide-x divide-tg-separator border-b border-tg-separator py-3 text-center">
          <div>
            <div class="text-[12px] text-tg-hint">Income</div>
            <div class="font-semibold tabular-nums text-income">{{ formatMoney(section.income_total, '') }}</div>
          </div>
          <div>
            <div class="text-[12px] text-tg-hint">Spending</div>
            <div class="font-semibold tabular-nums">{{ formatMoney(section.expense_total, '') }}</div>
          </div>
          <div>
            <div class="text-[12px] text-tg-hint">Net</div>
            <div class="font-semibold tabular-nums">{{ formatMoney(section.income_total - section.expense_total, '', { signed: true, type: section.income_total >= section.expense_total ? 'credit' : 'debit' }) }}</div>
          </div>
        </div>
        <NuxtLink
          v-for="item in topSpending(section)"
          :key="item.name"
          :to="{ path: '/transactions', query: { category: item.name } }"
          class="block px-4 py-2"
        >
          <div class="flex justify-between text-[15px]">
            <span>{{ item.name }}</span>
            <span class="tabular-nums">{{ formatMoney(item.total, String(currency)) }}</span>
          </div>
          <div class="mt-1 h-1.5 rounded-full bg-tg-secondary">
            <div class="h-1.5 rounded-full bg-tg-button" :style="{ width: `${item.width}%` }" />
          </div>
        </NuxtLink>
      </AppSection>

      <AppSection title="Balances" footer="Cards: last balance the bank reported. Cash: what you've recorded.">
        <div v-for="b in summary.balances" :key="b.account"
             class="flex items-center justify-between border-b border-tg-separator px-4 py-2.5 last:border-0">
          <div>
            <div class="text-[15px]">{{ b.label }}</div>
            <div class="text-[12px] text-tg-hint">{{ b.account }}<template v-if="b.as_of"> · {{ b.as_of }}</template></div>
          </div>
          <div class="tabular-nums">{{ b.amount === null ? '—' : formatMoney(b.amount, b.currency) }}</div>
        </div>
      </AppSection>

      <AppSection title="Debts">
        <p v-if="summary.debts.length === 0" class="px-4 py-3 text-tg-hint">Nobody owes anything.</p>
        <NuxtLink v-for="d in summary.debts" :key="d.person + d.currency" :to="`/debts/${encodeURIComponent(d.person)}`"
                  class="flex justify-between border-b border-tg-separator px-4 py-2.5 last:border-0">
          <span>{{ d.person }}</span>
          <span class="tabular-nums" :class="d.amount > 0 ? 'text-income' : 'text-tg-destructive'">
            {{ d.amount > 0 ? 'owes you' : 'you owe' }} {{ formatMoney(d.amount, d.currency) }}
          </span>
        </NuxtLink>
      </AppSection>
    </template>
  </div>
</template>
