<script setup lang="ts">
// Debts: who owes you, whom you owe, and adding a debt with no money moving now.
import type { Currency } from '~/types/finance'

const finance = useFinance()
const { successFeedback, errorFeedback } = useTelegram()
const { data: summary, refresh, error: loadError } = useAsyncData('summary-debts', () => finance.summary(currentMonth()))

const debts = computed(() => summary.value?.debts ?? [])
const owed = computed(() => debts.value.filter((d) => d.amount > 0))
const owing = computed(() => debts.value.filter((d) => d.amount < 0))
const owedTotal = computed(() => owed.value.filter((d) => d.currency === 'UZS').reduce((s, d) => s + d.amount, 0))
const owingTotal = computed(() => owing.value.filter((d) => d.currency === 'UZS').reduce((s, d) => s - d.amount, 0))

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
    <header class="mb-5 px-5">
      <h1 class="text-[24px] font-semibold tracking-[-0.02em]">Debts</h1>
      <p class="num mt-1 text-[14px] text-muted">
        Owed to you {{ formatCompact(owedTotal, 'UZS') }} · you owe {{ formatCompact(owingTotal, 'UZS') }}
      </p>
    </header>

    <p v-if="loadError" class="mx-5 mb-4 text-tg-destructive">{{ apiError(loadError) }}</p>

    <AppSection v-for="group in [{ title: 'Owe you', rows: owed }, { title: 'You owe', rows: owing }]" :key="group.title" :title="group.title">
      <p v-if="group.rows.length === 0" class="px-4 py-4 text-[14px] text-muted">Nobody.</p>
      <NuxtLink v-for="d in group.rows" :key="d.person + d.currency" :to="`/debts/${encodeURIComponent(d.person)}`"
                class="flex min-h-[56px] items-center gap-3 px-4 py-2 active:bg-fill">
        <PersonAvatar :name="d.person" />
        <span class="min-w-0 flex-1 truncate text-[15px]">{{ d.person }}</span>
        <span class="num text-[15px] font-semibold" :class="d.amount > 0 ? 'text-income' : ''">{{ formatCompact(d.amount, d.currency) }}</span>
        <svg viewBox="0 0 24 24" class="h-4 w-4 text-muted" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 5l7 7-7 7" /></svg>
      </NuxtLink>
    </AppSection>

    <AppSection title="Add a debt" footer="For money owed with nothing moving now. A loan paid from a card: open that transaction instead.">
      <div class="space-y-4 p-4">
        <div class="grid grid-cols-2 gap-1 rounded-[10px] bg-fill p-1">
          <button v-for="opt in [{ v: 'owes_me', l: 'They owe me' }, { v: 'i_owe', l: 'I owe them' }] as const" :key="opt.v"
                  class="rounded-[8px] py-2 text-[14px] font-medium"
                  :class="direction === opt.v ? 'bg-tg-section shadow-[0_1px_2px_rgb(0_0_0/0.08)]' : 'text-muted'"
                  @click="direction = opt.v">{{ opt.l }}</button>
        </div>
        <div>
          <label class="field-label" for="debt-person">Name</label>
          <input id="debt-person" v-model="person" class="field" placeholder="Javohir">
        </div>
        <div>
          <label class="field-label" for="debt-amount">Amount</label>
          <div class="flex gap-2">
            <input id="debt-amount" v-model="amountText" inputmode="decimal" class="field num flex-1" placeholder="100k">
            <select v-model="currency" class="field w-24" aria-label="Currency">
              <option>UZS</option>
              <option>USD</option>
            </select>
          </div>
        </div>
        <div>
          <label class="field-label" for="debt-note">Note</label>
          <input id="debt-note" v-model="note" class="field" placeholder="Optional" maxlength="200">
        </div>
        <p v-if="error" class="text-[14px] text-tg-destructive">{{ error }}</p>
        <button class="btn-primary w-full" :disabled="busy || !person.trim() || amount === null" @click="add">
          Add {{ amount === null ? 'debt' : formatCompact(amount, currency) }}
        </button>
      </div>
    </AppSection>
  </div>
</template>
