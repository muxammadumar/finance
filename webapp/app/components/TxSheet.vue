<script setup lang="ts">
// Bottom sheet for one transaction: category, note, split, debt, transfer.
import type { DebtType, Meta, Share, Transaction } from '~/types/finance'

const props = defineProps<{ tx: Transaction, meta: Meta }>()
const emit = defineEmits<{ close: [], changed: [tx: Transaction] }>()

const finance = useFinance()
const { successFeedback, errorFeedback, tapFeedback } = useTelegram()

const error = ref('')
const busy = ref(false)
const notes = ref(props.tx.notes ?? '')
const panel = ref<'none' | 'split' | 'debt'>('none')

const categories = computed(() =>
  props.tx.type === 'credit' ? props.meta.income_categories : props.meta.expense_categories,
)
const myShare = computed(() => props.tx.amount - (props.tx.shared_amount ?? 0))

async function run(action: () => Promise<Transaction>) {
  busy.value = true
  error.value = ''
  try {
    const updated = await action()
    successFeedback()
    emit('changed', updated)
    panel.value = 'none'
  } catch (e: unknown) {
    errorFeedback()
    error.value = apiError(e)
  } finally {
    busy.value = false
  }
}

function setCategory(category: string) {
  tapFeedback()
  run(() => finance.updateTransaction(props.tx.id, { category }))
}

function saveNotes() {
  if ((props.tx.notes ?? '') === notes.value) return
  run(() => finance.updateTransaction(props.tx.id, { notes: notes.value || null }))
}

// --- split ---------------------------------------------------------------
const splitNames = ref('')
const includeMe = ref(true)
const splitAmounts = ref<Record<string, string>>({})

const splitPeople = computed(() =>
  splitNames.value.split(',').map((n) => n.trim()).filter((n, i, all) => n && all.indexOf(n) === i),
)
const equalShare = computed(() => {
  const parts = splitPeople.value.length + (includeMe.value ? 1 : 0)
  return parts ? Math.floor((myShare.value * 100) / parts) / 100 : 0
})
const shares = computed<Share[]>(() =>
  splitPeople.value.map((person) => ({
    person,
    amount: parseAmount(splitAmounts.value[person] ?? '') ?? equalShare.value,
  })),
)

function submitSplit() {
  run(() => finance.split(props.tx.id, shares.value))
}

// --- debt payment ------------------------------------------------------------
const debtPerson = ref('')
const debtType = ref<DebtType>(props.tx.type === 'debit' ? 'lent' : 'returned')
const debtOptions = computed<{ value: DebtType, label: string }[]>(() =>
  props.tx.type === 'debit'
    ? [{ value: 'lent', label: 'I lent it' }, { value: 'repaid', label: 'I paid back a debt' }]
    : [{ value: 'returned', label: 'They paid me back' }, { value: 'borrowed', label: 'I borrowed it' }],
)

function submitDebt() {
  run(() => finance.markDebt(props.tx.id, debtPerson.value.trim(), debtType.value))
}
</script>

<template>
  <div class="fixed inset-0 z-30 flex flex-col justify-end bg-black/40" @click.self="emit('close')">
    <div class="max-h-[88dvh] overflow-y-auto rounded-t-2xl bg-tg-secondary pb-[calc(16px+env(safe-area-inset-bottom))]">
      <div class="flex justify-center pt-2"><div class="h-1 w-10 rounded-full bg-tg-hint/40" /></div>

      <div class="px-5 pb-4 pt-3 text-center">
        <div class="text-[28px] font-semibold tabular-nums" :class="tx.type === 'credit' ? 'text-income' : ''">
          {{ formatMoney(tx.amount, tx.currency, { signed: true, type: tx.type }) }}
        </div>
        <div class="mt-1 text-[15px]">{{ tx.merchant || tx.description }}</div>
        <div class="text-[13px] text-tg-hint">
          {{ tx.timestamp }} · {{ tx.card }}<template v-if="tx.balance !== null"> · balance {{ formatMoney(tx.balance, tx.currency) }}</template>
        </div>
        <div v-if="tx.shared_amount" class="mt-1 text-[13px] text-tg-hint">
          Split: others owe {{ formatMoney(tx.shared_amount, tx.currency) }}, your share {{ formatMoney(myShare, tx.currency) }}
        </div>
      </div>

      <p v-if="error" class="mx-4 mb-3 rounded-lg bg-tg-section px-4 py-2 text-[14px] text-tg-destructive">{{ error }}</p>

      <AppSection v-if="tx.kind" :footer="tx.kind === 'transfer' ? 'Moved between your own accounts: not counted as spending or income.' : 'Currency exchange: not counted as spending or income.'">
        <div class="flex items-center justify-between px-4 py-3">
          <span>{{ tx.kind === 'transfer' ? 'Transfer' : 'Exchange' }}</span>
          <button v-if="tx.kind === 'transfer'" class="text-tg-destructive" :disabled="busy"
                  @click="run(() => finance.setTransfer(tx.id, false))">
            Not a transfer
          </button>
        </div>
      </AppSection>

      <template v-else>
        <AppSection title="Category">
          <div class="flex flex-wrap gap-2 p-3">
            <button
              v-for="category in categories"
              :key="category"
              class="rounded-full px-3 py-1.5 text-[14px]"
              :class="tx.category === category ? 'bg-tg-button text-tg-button-text' : 'bg-tg-secondary'"
              :disabled="busy"
              @click="setCategory(category)"
            >
              {{ category }}
            </button>
          </div>
        </AppSection>

        <AppSection title="Note">
          <input v-model="notes" class="w-full px-4 py-3" placeholder="Add a note" maxlength="200" @blur="saveNotes">
        </AppSection>

        <AppSection title="Actions">
          <button v-if="tx.type === 'debit'" class="block w-full border-b border-tg-separator px-4 py-3 text-left text-tg-link"
                  @click="panel = panel === 'split' ? 'none' : 'split'">
            ✂️ Split with people
          </button>
          <div v-if="panel === 'split'" class="space-y-2 border-b border-tg-separator px-4 py-3">
            <input v-model="splitNames" class="w-full rounded-lg bg-tg-secondary px-3 py-2" placeholder="Names, e.g. Ali, Temur, Javohir">
            <label class="flex items-center gap-2 text-[14px]">
              <input v-model="includeMe" type="checkbox"> I'm in it too (equal shares)
            </label>
            <div v-for="share in shares" :key="share.person" class="flex items-center justify-between gap-3">
              <span>{{ share.person }} owes</span>
              <input v-model="splitAmounts[share.person]" inputmode="decimal"
                     class="w-36 rounded-lg bg-tg-secondary px-3 py-1.5 text-right"
                     :placeholder="formatMoney(equalShare, tx.currency)">
            </div>
            <button class="w-full rounded-xl bg-tg-button py-2.5 font-medium text-tg-button-text disabled:opacity-50"
                    :disabled="busy || shares.length === 0" @click="submitSplit">
              Split
            </button>
          </div>

          <button class="block w-full border-b border-tg-separator px-4 py-3 text-left text-tg-link"
                  @click="panel = panel === 'debt' ? 'none' : 'debt'">
            🤝 Loan or repayment with someone
          </button>
          <div v-if="panel === 'debt'" class="space-y-2 border-b border-tg-separator px-4 py-3">
            <input v-model="debtPerson" class="w-full rounded-lg bg-tg-secondary px-3 py-2" placeholder="Name">
            <select v-model="debtType" class="w-full rounded-lg bg-tg-secondary px-3 py-2">
              <option v-for="option in debtOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
            </select>
            <button class="w-full rounded-xl bg-tg-button py-2.5 font-medium text-tg-button-text disabled:opacity-50"
                    :disabled="busy || !debtPerson.trim()" @click="submitDebt">
              Save
            </button>
          </div>

          <button class="block w-full px-4 py-3 text-left text-tg-link" :disabled="busy"
                  @click="run(() => finance.setTransfer(tx.id, true))">
            ↔️ Mark as transfer between my accounts
          </button>
        </AppSection>
      </template>

      <div class="px-3">
        <button class="w-full rounded-xl bg-tg-section py-3 font-medium text-tg-link" @click="emit('close')">
          Done
        </button>
      </div>
    </div>
  </div>
</template>
