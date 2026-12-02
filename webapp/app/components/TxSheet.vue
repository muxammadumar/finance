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
const showCategories = ref(!props.tx.category)
useEscapeKey(() => emit('close'))

const categories = computed(() =>
  props.tx.type === 'credit' ? props.meta.income_categories : props.meta.expense_categories,
)
const myShare = computed(() => props.tx.amount - (props.tx.shared_amount ?? 0))

// Writes go one after another, so an older response never lands on a newer one.
let queue: Promise<void> = Promise.resolve()

function run(action: () => Promise<Transaction>): Promise<void> {
  queue = queue.then(() => perform(action))
  return queue
}

async function perform(action: () => Promise<Transaction>) {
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
    notes.value = props.tx.notes ?? ''
  } finally {
    busy.value = false
  }
}

async function setCategory(category: string) {
  tapFeedback()
  await run(() => finance.updateTransaction(props.tx.id, { category }))
  if (!error.value) showCategories.value = false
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
    <div class="max-h-[88dvh] overflow-y-auto rounded-t-2xl bg-tg-secondary pb-[calc(16px+env(safe-area-inset-bottom))]"
         role="dialog" aria-modal="true" aria-labelledby="tx-sheet-title">
      <div class="flex justify-center pt-2"><div class="h-1 w-10 rounded-full bg-tg-hint/40" aria-hidden="true" /></div>

      <div class="px-5 pb-4 pt-3 text-center">
        <div id="tx-sheet-title" class="num text-[28px] font-bold tracking-[-0.02em]" :class="tx.type === 'credit' ? 'text-income' : ''">
          {{ formatMoney(tx.amount, tx.currency, { signed: true, type: tx.type }) }}
        </div>
        <div class="mt-1 text-[15px]">{{ tx.merchant || tx.description }}</div>
        <div class="text-[13px] text-muted">
          {{ formatWhen(tx.timestamp) }} · {{ tx.card }}<template v-if="tx.balance !== null"> · balance {{ formatMoney(tx.balance, tx.currency) }}</template>
        </div>
        <div v-if="tx.shared_amount" class="mt-1 text-[13px] text-muted">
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
        <AppSection>
          <button type="button" class="flex min-h-12 w-full items-center gap-3 px-4 text-left"
                  :aria-expanded="showCategories" @click="showCategories = !showCategories">
            <span class="w-20 shrink-0 text-muted">Category</span>
            <span class="min-w-0 flex-1 truncate text-right">{{ tx.category ?? 'None' }}</span>
            <svg viewBox="0 0 24 24" class="h-4 w-4 shrink-0 text-muted transition-transform" :class="showCategories ? 'rotate-90' : ''"
                 fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
          </button>
          <div v-if="showCategories" class="flex flex-wrap gap-2 px-4 pb-4">
            <button
              v-for="category in categories"
              :key="category"
              type="button"
              class="min-h-11 rounded-full px-4 text-[14px] transition-colors"
              :class="tx.category === category ? 'bg-ink text-tg-bg' : 'bg-fill'"
              :aria-pressed="tx.category === category"
              :disabled="busy"
              @click="setCategory(category)"
            >
              {{ category }}
            </button>
          </div>
          <label class="flex min-h-12 items-center gap-3 border-t border-tg-separator px-4">
            <span class="w-20 shrink-0 text-muted">Note</span>
            <input v-model="notes" class="min-h-11 min-w-0 flex-1 text-right" placeholder="Add a note" maxlength="200" @blur="saveNotes">
          </label>
        </AppSection>

        <AppSection>
          <button v-if="tx.type === 'debit'" type="button" class="flex min-h-12 w-full items-center justify-between px-4 text-left"
                  :aria-expanded="panel === 'split'" @click="panel = panel === 'split' ? 'none' : 'split'">
            Split with people
            <svg viewBox="0 0 24 24" class="h-4 w-4 text-muted transition-transform" :class="panel === 'split' ? 'rotate-90' : ''"
                 fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
          </button>
          <div v-if="panel === 'split'" class="space-y-2 px-4 pb-4">
            <input v-model="splitNames" class="field" placeholder="Names, e.g. Ali, Temur, Javohir" aria-label="Names, separated by commas">
            <label class="flex min-h-11 items-center gap-3 text-[14px]">
              <input v-model="includeMe" type="checkbox" class="h-5 w-5 accent-current"> I'm in it too (equal shares)
            </label>
            <div v-for="share in shares" :key="share.person" class="flex items-center justify-between gap-3">
              <span>{{ share.person }} owes</span>
              <input v-model="splitAmounts[share.person]" inputmode="decimal"
                     class="field num w-36 text-right" :aria-label="`${share.person} owes`"
                     :placeholder="formatMoney(equalShare, tx.currency)">
            </div>
            <button class="btn-primary w-full"
                    :disabled="busy || shares.length === 0" @click="submitSplit">
              Split between {{ shares.length + (includeMe ? 1 : 0) || '…' }}
            </button>
          </div>

          <button type="button" class="flex min-h-12 w-full items-center justify-between border-t border-tg-separator px-4 text-left"
                  :aria-expanded="panel === 'debt'" @click="panel = panel === 'debt' ? 'none' : 'debt'">
            Loan or repayment
            <svg viewBox="0 0 24 24" class="h-4 w-4 text-muted transition-transform" :class="panel === 'debt' ? 'rotate-90' : ''"
                 fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
          </button>
          <div v-if="panel === 'debt'" class="space-y-2 px-4 pb-4">
            <input v-model="debtPerson" class="field" placeholder="Name" aria-label="Name">
            <select v-model="debtType" class="field" aria-label="What it was">
              <option v-for="option in debtOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
            </select>
            <button class="btn-primary w-full"
                    :disabled="busy || !debtPerson.trim()" @click="submitDebt">
              Save
            </button>
          </div>

          <button type="button" class="flex min-h-12 w-full items-center border-t border-tg-separator px-4 text-left" :disabled="busy"
                  @click="run(() => finance.setTransfer(tx.id, true))">
            Mark as transfer between my accounts
          </button>
        </AppSection>
      </template>

      <div class="px-3">
        <button class="min-h-11 w-full rounded-xl bg-tg-section py-3 font-medium" @click="emit('close')">
          Done
        </button>
      </div>
    </div>
  </div>
</template>
