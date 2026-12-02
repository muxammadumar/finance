<script setup lang="ts">
// ‹ December 2026 › — v-model is a "YYYY-MM" string; can't go past this month.
const month = defineModel<string>({ required: true })
const { tapFeedback } = useTelegram()

const isCurrent = computed(() => month.value >= currentMonth())

function move(delta: number) {
  tapFeedback()
  month.value = shiftMonth(month.value, delta)
}
</script>

<template>
  <div class="flex items-center justify-between px-4 py-3">
    <button class="px-3 py-1 text-2xl text-tg-link" aria-label="Previous month" @click="move(-1)">
      ‹
    </button>
    <span class="text-[17px] font-semibold">{{ monthLabel(month) }}</span>
    <button
      class="px-3 py-1 text-2xl text-tg-link disabled:opacity-30"
      aria-label="Next month"
      :disabled="isCurrent"
      @click="move(1)"
    >
      ›
    </button>
  </div>
</template>
