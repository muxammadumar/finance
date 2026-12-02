<script setup lang="ts">
// Add a cash expense/income, a transfer or an exchange (same rules as the bot).
import type { Currency, EntryKind } from '~/types/finance'

const finance = useFinance()
const { data: meta } = useMeta()
const { successFeedback, errorFeedback } = useTelegram()

const KINDS: { value: EntryKind, label: string }[] = [
  { value: 'expense', label: 'Expense' },
  { value: 'income', label: 'Income' },
  { value: 'transfer', label: 'Transfer' },
  { value: 'exchange', label: 'Exchange' },
]

const kind = ref<EntryKind>('expense')
const amountText = ref('')
const currency = ref<Currency>('UZS')
const account = ref('Cash UZS')
const toAccount = ref('Cash USD')
const toAmountText = ref('')
const category = ref('')
const description = ref('')
const when = ref(nowTimestamp().replace(' ', 'T'))
const busy = ref(false)
const error = ref('')
const saved = ref('')
const KIND_VERB: Record<EntryKind, string> = {
  expense: 'Add expense', income: 'Add income', transfer: 'Move', exchange: 'Exchange', debt: 'Add debt',
}
const saveLabel = computed(() =>
  amount.value === null ? KIND_VERB[kind.value] : `${KIND_VERB[kind.value]} ${formatCompact(amount.value, currency.value)}`,
)

const amount = computed(() => parseAmount(amountText.value))
const toAmount = computed(() => parseAmount(toAmountText.value))
const toCurrency = computed<Currency>(() => (currency.value === 'UZS' ? 'USD' : 'UZS'))
const categories = computed(() =>
  kind.value === 'income' ? meta.value?.income_categories ?? [] : meta.value?.expense_categories ?? [],
)
const needsTarget = computed(() => kind.value === 'transfer' || kind.value === 'exchange')
const canSave = computed(() =>
  amount.value !== null && (kind.value !== 'exchange' || toAmount.value !== null) && !busy.value,
)

// A confirmation belongs to the entry just saved, not the next one being typed.
watch(kind, () => { saved.value = '' })
watch(amountText, (text) => { if (text) saved.value = '' })

async function save() {
  if (!canSave.value || amount.value === null) return
  busy.value = true
  error.value = ''
  saved.value = ''
  try {
    await finance.addEntry({
      kind: kind.value,
      amount: amount.value,
      currency: currency.value,
      account: account.value,
      to_account: needsTarget.value ? toAccount.value : null,
      to_amount: kind.value === 'exchange' ? toAmount.value : null,
      to_currency: kind.value === 'exchange' ? toCurrency.value : null,
      category: needsTarget.value ? null : category.value || null,
      description: description.value.trim() || null,
      timestamp: when.value.replace('T', ' '),
    })
    successFeedback()
    const what = KINDS.find((k) => k.value === kind.value)?.label ?? 'Entry'
    saved.value = `Saved: ${what.toLowerCase()} ${formatCompact(amount.value, currency.value)}`
    amountText.value = ''
    toAmountText.value = ''
    description.value = ''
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
    <header class="mb-4 px-5">
      <h1 class="text-[24px] font-semibold tracking-[-0.02em]">Add</h1>
      <p class="mt-1 text-[14px] text-muted">Cash, a transfer or an exchange</p>
    </header>
    <SegmentedControl v-model="kind" :options="KINDS" label="Kind of entry" class="mx-4 mb-4" />

    <AppSection :footer="kind === 'expense' || kind === 'income' ? 'Card payments come in from the bank by themselves; for a card this sets the category of that bank transaction.' : undefined">
      <div class="flex border-b border-tg-separator">
        <input v-model="amountText" inputmode="decimal" class="num min-w-0 flex-1 px-4 py-4 text-[28px] font-semibold tracking-[-0.02em] placeholder:font-normal" placeholder="45k" aria-label="Amount">
        <select v-model="currency" class="min-h-11 px-4 font-medium" aria-label="Currency">
          <option>UZS</option>
          <option>USD</option>
        </select>
      </div>
      <label class="flex items-center justify-between border-b border-tg-separator px-4 py-0.5">
        <span class="text-muted">{{ needsTarget ? 'From' : 'Account' }}</span>
        <select v-model="account" class="min-h-11 text-right">
          <option v-for="a in meta?.accounts ?? []" :key="a.name" :value="a.name">{{ a.label }}</option>
        </select>
      </label>
      <label v-if="needsTarget" class="flex items-center justify-between border-b border-tg-separator px-4 py-0.5">
        <span class="text-muted">To</span>
        <select v-model="toAccount" class="min-h-11 text-right">
          <option v-for="a in meta?.accounts ?? []" :key="a.name" :value="a.name">{{ a.label }}</option>
        </select>
      </label>
      <div v-if="kind === 'exchange'" class="flex border-b border-tg-separator">
        <input v-model="toAmountText" inputmode="decimal" class="min-w-0 flex-1 px-4 py-3" placeholder="You got" aria-label="Amount received">
        <span class="px-4 py-3 text-muted">{{ toCurrency }}</span>
      </div>
      <label v-if="!needsTarget" class="flex items-center justify-between border-b border-tg-separator px-4 py-0.5">
        <span class="text-muted">Category</span>
        <select v-model="category" class="min-h-11 text-right">
          <option value="">Other</option>
          <option v-for="c in categories" :key="c" :value="c">{{ c }}</option>
        </select>
      </label>
      <input v-model="description" class="w-full border-b border-tg-separator px-4 py-3" placeholder="What for (optional)" aria-label="What for" maxlength="200">
      <label class="flex items-center justify-between px-4 py-0.5">
        <span class="text-muted">When</span>
        <input v-model="when" type="datetime-local" class="min-h-11 text-right">
      </label>
    </AppSection>

    <div class="px-4">
      <p v-if="error" class="mb-2 text-[14px] text-tg-destructive">{{ error }}</p>
      <p v-if="saved" class="mb-2 text-[14px] text-income">{{ saved }}</p>
      <button class="btn-primary w-full"
              :disabled="!canSave" @click="save">
        {{ saveLabel }}
      </button>
    </div>
  </div>
</template>
