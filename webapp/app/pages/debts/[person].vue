<script setup lang="ts">
// One person: open balance per currency, settle it, and the full history.
import type { Currency } from '~/types/finance'

const route = useRoute()
const name = computed(() => String(route.params.person))
const finance = useFinance()
const { successFeedback, errorFeedback } = useTelegram()

const { data: history, refresh, error: loadError } = useAsyncData(
  () => `debt-${name.value}`,
  () => finance.personHistory(name.value),
)

const confirming = ref<string | null>(null)
const error = ref('')
const settling = ref(false)

async function settle(currency: string) {
  if (settling.value) return
  if (confirming.value !== currency) {
    confirming.value = currency
    return
  }
  confirming.value = null
  error.value = ''
  settling.value = true
  try {
    history.value = await finance.settle(name.value, currency as Currency)
    successFeedback()
  } catch (e: unknown) {
    errorFeedback()
    error.value = apiError(e)
    await refresh()
  } finally {
    settling.value = false
  }
}
</script>

<template>
  <div class="pt-4">
    <div class="px-4 pb-4">
      <NuxtLink to="/debts" class="-ml-1 inline-flex min-h-11 items-center px-1 text-[15px] font-medium">‹ Debts</NuxtLink>
      <h1 class="mt-1 text-[24px] font-semibold tracking-[-0.02em]">{{ history?.person ?? name }}</h1>
    </div>

    <p v-if="loadError" class="mx-4 mb-3 text-tg-destructive">{{ apiError(loadError) }}</p>
    <p v-if="error" class="mx-4 mb-3 text-tg-destructive">{{ error }}</p>

    <AppSection title="Balance">
      <p v-if="history && history.balance.length === 0" class="px-4 py-3 text-muted">All settled.</p>
      <div v-for="b in history?.balance ?? []" :key="b.currency"
           class="flex items-center justify-between border-b border-tg-separator px-4 py-3 last:border-0">
        <div>
          <div class="num text-[15px] font-semibold" :class="b.amount > 0 ? 'text-income' : ''">
            {{ b.amount > 0 ? 'Owes you' : 'You owe' }} {{ formatCompact(b.amount, b.currency) }}
          </div>
        </div>
        <button class="min-h-11 rounded-full bg-fill px-4 text-[14px] font-medium" :disabled="settling" @click="settle(b.currency)">
          {{ confirming === b.currency ? 'Tap again to confirm' : 'Mark as paid' }}
        </button>
      </div>
    </AppSection>

    <AppSection title="History">
      <p v-if="history && history.entries.length === 0" class="px-4 py-3 text-muted">No entries.</p>
      <div v-for="entry in history?.entries ?? []" :key="entry.id"
           class="flex items-center justify-between border-b border-tg-separator px-4 py-2.5 last:border-0">
        <div class="min-w-0">
          <div class="truncate text-[15px]">{{ entry.note || (entry.transaction_id ? `Transaction #${entry.transaction_id}` : 'Debt') }}</div>
          <div class="text-[13px] text-muted">{{ formatWhen(entry.timestamp) }}</div>
        </div>
        <div class="shrink-0 tabular-nums" :class="entry.amount > 0 ? 'text-income' : ''">
          {{ formatCompact(entry.amount, entry.currency, { signed: true, type: entry.amount > 0 ? 'credit' : 'debit' }) }}
        </div>
      </div>
    </AppSection>
  </div>
</template>
