<script setup lang="ts">
// Set a cash account to what is really in the wallet; the difference is saved
// as an adjustment that is not counted as income or spending.
import type { Balance } from '~/types/finance'

const props = defineProps<{ balance: Balance }>()
const emit = defineEmits<{ close: [], saved: [balances: Balance[]] }>()

const finance = useFinance()
const { successFeedback, errorFeedback } = useTelegram()
const amountText = ref('')
const busy = ref(false)
const error = ref('')
useEscapeKey(() => emit('close'))
const input = ref<HTMLInputElement | null>(null)
onMounted(() => input.value?.focus())
const amount = computed(() => (amountText.value.trim() === '0' ? 0 : parseAmount(amountText.value)))

async function save() {
  if (amount.value === null) return
  busy.value = true
  error.value = ''
  try {
    const result = await finance.setBalance(props.balance.account, amount.value)
    successFeedback()
    emit('saved', result.balances)
  } catch (e: unknown) {
    errorFeedback()
    error.value = apiError(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="fixed inset-0 z-30 flex flex-col justify-end bg-black/40" @click.self="emit('close')">
    <div class="rounded-t-2xl bg-tg-bg px-4 pb-[calc(16px+env(safe-area-inset-bottom))] pt-5"
         role="dialog" aria-modal="true" aria-labelledby="cash-sheet-title">
      <h2 id="cash-sheet-title" class="text-[20px] font-semibold">{{ balance.label }}</h2>
      <p class="mt-1 text-[14px] text-muted">
        Now {{ formatCompact(balance.amount ?? 0, balance.currency) }}. Enter what is in your wallet.
      </p>
      <label class="field-label mt-5" for="cash-amount">Amount, {{ balance.currency }}</label>
      <input id="cash-amount" ref="input" v-model="amountText" inputmode="decimal"
             class="field num text-[20px]" :placeholder="balance.currency === 'USD' ? 'e.g. 800' : 'e.g. 150k'">
      <p v-if="error" class="mt-2 text-[14px] text-tg-destructive">{{ error }}</p>
      <button class="btn-primary mt-4 w-full" :disabled="busy || amount === null" @click="save">
        Set to {{ amount === null ? '…' : formatCompact(amount, balance.currency) }}
      </button>
      <p class="mt-3 text-[13px] text-muted">Saved as an adjustment, not as income or spending.</p>
    </div>
  </div>
</template>
