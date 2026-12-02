<script setup lang="ts">
import type { Transaction } from '~/types/finance'

const props = defineProps<{ tx: Transaction }>()
defineEmits<{ select: [tx: Transaction] }>()

/** Drop the bank's location tail: "X, Tashkent" and "X, UZ" -> "X". Commas inside amounts stay. */
const title = computed(() =>
  (props.tx.merchant || props.tx.description || 'Transaction')
    .replace(/,\s*[A-Z]{2}$/, '')
    .replace(/,\s*(Tashkent|Toshkent)$/i, '')
    .trim(),
)
const notCounted = computed(() => props.tx.kind !== null)
const subtitle = computed(() => {
  const what = props.tx.kind === 'transfer' ? 'Transfer'
    : props.tx.kind === 'exchange' ? 'Exchange'
      : props.tx.kind === 'adjustment' ? 'Balance set'
        : props.tx.category ?? 'Uncategorized'
  return [what, props.tx.card, props.tx.timestamp.slice(11)].filter(Boolean).join(' · ')
})
</script>

<template>
  <button class="flex min-h-[56px] w-full items-center gap-3 px-4 py-2 text-left active:bg-fill" @click="$emit('select', tx)">
    <div class="min-w-0 flex-1">
      <div class="truncate text-[15px]" :class="notCounted ? 'text-muted' : ''">{{ title }}</div>
      <div class="truncate text-[13px] text-muted">
        {{ subtitle }}<template v-if="tx.shared_amount"> · split</template>
      </div>
    </div>
    <div class="num shrink-0 text-[15px] font-semibold"
         :class="notCounted ? 'font-normal text-muted' : tx.type === 'credit' ? 'text-income' : ''">
      {{ formatCompact(tx.amount, tx.currency, { signed: true, type: tx.type }) }}
    </div>
  </button>
</template>
