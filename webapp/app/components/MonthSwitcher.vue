<script setup lang="ts">
// Previous / next month arrows; can't go past this month. v-model is "YYYY-MM".
const month = defineModel<string>({ required: true })
const { tapFeedback } = useTelegram()
const isCurrent = computed(() => month.value >= currentMonth())

function move(delta: number) {
  tapFeedback()
  month.value = shiftMonth(month.value, delta)
}
</script>

<template>
  <div class="flex items-center gap-1">
    <button class="grid h-9 w-9 place-items-center rounded-full bg-fill" aria-label="Previous month" @click="move(-1)">
      <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M15 5l-7 7 7 7" /></svg>
    </button>
    <button class="grid h-9 w-9 place-items-center rounded-full bg-fill disabled:opacity-30" aria-label="Next month"
            :disabled="isCurrent" @click="move(1)">
      <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M9 5l7 7-7 7" /></svg>
    </button>
  </div>
</template>
