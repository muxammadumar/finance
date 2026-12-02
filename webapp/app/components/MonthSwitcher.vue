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
  <div class="-mr-1.5 flex items-center">
    <!-- 44px tap target around a 36px circle. -->
    <button class="group grid h-11 w-11 place-items-center" aria-label="Previous month" @click="move(-1)">
      <span class="grid h-9 w-9 place-items-center rounded-full bg-fill">
        <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg>
      </span>
    </button>
    <button class="group grid h-11 w-11 place-items-center disabled:opacity-30" aria-label="Next month"
            :disabled="isCurrent" @click="move(1)">
      <span class="grid h-9 w-9 place-items-center rounded-full bg-fill">
        <svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
      </span>
    </button>
  </div>
</template>
