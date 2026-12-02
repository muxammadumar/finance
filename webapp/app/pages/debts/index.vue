<script setup lang="ts">
// Debts: who owes what, and adding a debt with no money moving now.
import type { Currency } from '~/types/finance'

const finance = useFinance()
const { successFeedback, errorFeedback } = useTelegram()
const { data: summary, refresh, error: loadError } = useAsyncData('summary-debts', () => finance.summary(currentMonth()))

const debts = computed(() => summary.value?.debts ?? [])
const owed = computed(() => debts.value.filter((d) => d.amount > 0))
const owing = computed(() => debts.value.filter((d) => d.amount < 0))

const person = ref('')
const direction = ref<'owes_me' | 'i_owe'>('owes_me')
const amountText = ref('')
const currency = ref<Currency>('UZS')
const note = ref('')
const busy = ref(false)
const error = ref('')

const amount = computed(() => parseAmount(amountText.value))

async function add() {
  if (!person.value.trim() || amount.value === null) return
  busy.value = true
  error.value = ''
  try {
    await finance.addIou({
      person: person.value.trim(), direction: direction.value, amount: amount.value,
      currency: currency.value, note: note.value.trim() || null,
    })
    successFeedback()
    person.value = ''
    amountText.value = ''
    note.value = ''
    await refresh()
  } catch (e: unknown) {
    errorFeedback()
    error.value = apiError(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="pt-4">
    <p v-if="loadError" class="mx-4 mb-3 text-tg-destructive">{{ apiError(loadError) }}</p>

    <AppSection title="Owe you">
      <p v-if="owed.length === 0" class="px-4 py-3 text-tg-hint">Nobody.</p>
      <NuxtLink v-for="d in owed" :key="d.person + d.currency" :to="`/debts/${encodeURIComponent(d.person)}`"
                class="flex justify-between border-b border-tg-separator px-4 py-3 last:border-0">
        <span>{{ d.person }}</span>
        <span class="tabular-nums text-income">{{ formatMoney(d.amount, d.currency) }} ›</span>
      </NuxtLink>
    </AppSection>

    <AppSection title="You owe">
      <p v-if="owing.length === 0" class="px-4 py-3 text-tg-hint">Nobody.</p>
      <NuxtLink v-for="d in owing" :key="d.person + d.currency" :to="`/debts/${encodeURIComponent(d.person)}`"
                class="flex justify-between border-b border-tg-separator px-4 py-3 last:border-0">
        <span>{{ d.person }}</span>
        <span class="tabular-nums text-tg-destructive">{{ formatMoney(d.amount, d.currency) }} ›</span>
      </NuxtLink>
    </AppSection>

    <AppSection title="Add a debt" footer="For money owed with nothing moving now. Loans paid from a card: open the transaction instead.">
      <div class="grid grid-cols-2 gap-1 p-2">
        <button class="rounded-lg py-2 text-[14px]" :class="direction === 'owes_me' ? 'bg-tg-button text-tg-button-text' : 'bg-tg-secondary'"
                @click="direction = 'owes_me'">They owe me</button>
        <button class="rounded-lg py-2 text-[14px]" :class="direction === 'i_owe' ? 'bg-tg-button text-tg-button-text' : 'bg-tg-secondary'"
                @click="direction = 'i_owe'">I owe them</button>
      </div>
      <input v-model="person" class="w-full border-t border-tg-separator px-4 py-3" placeholder="Name">
      <div class="flex border-t border-tg-separator">
        <input v-model="amountText" inputmode="decimal" class="flex-1 px-4 py-3" placeholder="Amount, e.g. 100k">
        <select v-model="currency" class="px-4">
          <option>UZS</option>
          <option>USD</option>
        </select>
      </div>
      <input v-model="note" class="w-full border-t border-tg-separator px-4 py-3" placeholder="Note (optional)" maxlength="200">
      <div class="p-3">
        <p v-if="error" class="mb-2 text-[14px] text-tg-destructive">{{ error }}</p>
        <button class="w-full rounded-xl bg-tg-button py-3 font-medium text-tg-button-text disabled:opacity-50"
                :disabled="busy || !person.trim() || amount === null" @click="add">
          Add debt
        </button>
      </div>
    </AppSection>
  </div>
</template>
