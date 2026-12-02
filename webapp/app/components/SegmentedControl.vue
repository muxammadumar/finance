<script setup lang="ts" generic="T extends string">
// One choice out of a few: the chosen one is a raised surface on a quiet fill.
defineProps<{ options: readonly { value: T, label: string }[], label: string }>()
const model = defineModel<T>({ required: true })
const { tapFeedback } = useTelegram()

function choose(value: T) {
  if (value === model.value) return
  tapFeedback()
  model.value = value
}
</script>

<template>
  <div class="grid gap-1 rounded-[12px] bg-fill p-1" role="group" :aria-label="label"
       :style="{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }">
    <button v-for="option in options" :key="option.value" type="button"
            class="min-h-11 rounded-[8px] text-[14px] font-medium transition-colors"
            :class="model === option.value ? 'bg-tg-section' : 'opacity-80'"
            :aria-pressed="model === option.value" @click="choose(option.value)">
      {{ option.label }}
    </button>
  </div>
</template>
