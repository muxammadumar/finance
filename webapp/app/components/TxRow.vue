<script setup lang="ts">
import type { Transaction } from '~/types/finance'

const props = defineProps<{ tx: Transaction }>()
defineEmits<{ select: [tx: Transaction] }>()

const title = computed(() => props.tx.merchant || props.tx.description || 'Transaction')
const subtitle = computed(() => {
  const parts = [props.tx.category ?? 'Uncategorized', props.tx.card, props.tx.timestamp.slice(11)]
  return parts.filter(Boolean).join(' · ')
})
const badge = computed(() => {
  if (props.tx.kind === 'transfer') return '↔ transfer'
  if (props.tx.kind === 'exchange') return '⇄ exchange'
  if (props.tx.shared_amount) return `✂ split`
  return null
})
</script>

<template>
  <button
    class="flex w-full items-center gap-3 px-4 py-2.5 text-left active:bg-tg-secondary"
    @click="$emit('select', tx)"
  >
    <div class="min-w-0 flex-1">
      <div class="truncate text-[16px]">{{ title }}</div>
      <div class="truncate text-[13px] text-tg-hint">
        {{ subtitle }}
        <span v-if="badge" class="ml-1 rounded bg-tg-secondary px-1.5 py-0.5 text-[11px]">{{ badge }}</span>
      </div>
    </div>
    <div
      class="shrink-0 text-[16px] font-medium tabular-nums"
      :class="[tx.type === 'credit' ? 'text-income' : '', tx.kind ? 'opacity-50' : '']"
    >
      {{ formatMoney(tx.amount, tx.currency, { signed: true, type: tx.type }) }}
    </div>
  </button>
</template>
