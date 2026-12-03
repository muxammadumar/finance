<script setup lang="ts">
// Each budget as a bar against its limit, used on Stats and (compact) on Home.
// Compact drops the note line unless a budget is over, so the overrun is said
// in words, not only in colour.
import type { BudgetStatus } from '~/types/finance'

const props = defineProps<{ budgets: BudgetStatus[], compact?: boolean }>()

const rows = computed(() => props.budgets.map((b) => ({ ...b, bar: budgetBar(b) })))
</script>

<template>
  <ul>
    <li v-for="b in rows" :key="b.category" class="px-4" :class="compact ? 'py-2' : 'py-2.5'">
      <div class="flex items-baseline justify-between gap-3">
        <span class="truncate text-[15px]">{{ b.category }}</span>
        <span class="num shrink-0 text-[15px] font-semibold">{{ b.bar.amounts }}</span>
      </div>
      <div v-if="!compact || b.bar.over" class="num text-[13px]" :class="b.bar.over ? 'text-tg-destructive' : 'text-muted'">
        {{ b.bar.note }}
      </div>
      <div class="mt-1.5 h-[6px] rounded-full bg-fill" aria-hidden="true">
        <div class="h-[6px] rounded-full" :class="b.bar.over ? 'bg-tg-destructive' : 'bg-ink'" :style="{ width: `${b.bar.width}%` }" />
      </div>
    </li>
  </ul>
</template>
