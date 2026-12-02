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

async function save() {
  if (!canSave.value || amount.value === null) return
  busy.value = true
  error.value = ''
  saved.value = ''
  try {
    const result = await finance.addEntry({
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
    saved.value = `Saved (${result.transactions.map((t) => `#${t.id}`).join(', ')}).`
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
    <div class="mx-3 mb-4 grid grid-cols-4 gap-1 rounded-xl bg-tg-section p-1">
      <button v-for="k in KINDS" :key="k.value" class="rounded-lg py-2 text-[14px]"
              :class="kind === k.value ? 'bg-tg-button text-tg-button-text' : ''" @click="kind = k.value">
        {{ k.label }}
      </button>
    </div>

    <AppSection :footer="kind === 'expense' || kind === 'income' ? 'Card payments come in from the bank by themselves; for a card this sets the category of that bank transaction.' : undefined">
      <div class="flex border-b border-tg-separator">
        <input v-model="amountText" inputmode="decimal" class="flex-1 px-4 py-3 text-[20px]" placeholder="Amount, e.g. 45k">
        <select v-model="currency" class="px-4">
          <option>UZS</option>
          <option>USD</option>
        </select>
      </div>
      <label class="flex items-center justify-between border-b border-tg-separator px-4 py-3">
        <span class="text-tg-hint">{{ needsTarget ? 'From' : 'Account' }}</span>
        <select v-model="account" class="text-right">
          <option v-for="a in meta?.accounts ?? []" :key="a.name" :value="a.name">{{ a.label }}</option>
        </select>
      </label>
      <label v-if="needsTarget" class="flex items-center justify-between border-b border-tg-separator px-4 py-3">
        <span class="text-tg-hint">To</span>
        <select v-model="toAccount" class="text-right">
          <option v-for="a in meta?.accounts ?? []" :key="a.name" :value="a.name">{{ a.label }}</option>
        </select>
      </label>
      <div v-if="kind === 'exchange'" class="flex border-b border-tg-separator">
        <input v-model="toAmountText" inputmode="decimal" class="flex-1 px-4 py-3" placeholder="You got">
        <span class="px-4 py-3 text-tg-hint">{{ toCurrency }}</span>
      </div>
      <label v-if="!needsTarget" class="flex items-center justify-between border-b border-tg-separator px-4 py-3">
        <span class="text-tg-hint">Category</span>
        <select v-model="category" class="text-right">
          <option value="">Other</option>
          <option v-for="c in categories" :key="c" :value="c">{{ c }}</option>
        </select>
      </label>
      <input v-model="description" class="w-full border-b border-tg-separator px-4 py-3" placeholder="What for (optional)" maxlength="200">
      <label class="flex items-center justify-between px-4 py-3">
        <span class="text-tg-hint">When</span>
        <input v-model="when" type="datetime-local" class="text-right">
      </label>
    </AppSection>

    <div class="px-3">
      <p v-if="error" class="mb-2 text-[14px] text-tg-destructive">{{ error }}</p>
      <p v-if="saved" class="mb-2 text-[14px] text-income">{{ saved }}</p>
      <button class="w-full rounded-xl bg-tg-button py-3 font-medium text-tg-button-text disabled:opacity-50"
              :disabled="!canSave" @click="save">
        Save
      </button>
    </div>
  </div>
</template>
