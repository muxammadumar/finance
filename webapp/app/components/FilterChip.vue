<script setup lang="ts">
// A filter that shows only its current value, so it is as wide as that word.
// The native select sits invisibly on top: the phone's own picker opens.
const props = defineProps<{ options: readonly { value: string, label: string }[], placeholder: string, label: string }>()
const model = defineModel<string>({ required: true })

const isSet = computed(() => model.value !== '')
// A value from a link (?category=…) may not be in the list yet; show it anyway.
const shown = computed(() =>
  isSet.value && !props.options.some((o) => o.value === model.value)
    ? [...props.options, { value: model.value, label: model.value }]
    : props.options,
)
const text = computed(() => shown.value.find((o) => o.value === model.value)?.label ?? props.placeholder)
</script>

<template>
  <span class="relative inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded-full pl-4 pr-3 text-[14px] transition-colors"
        :class="isSet ? 'bg-ink text-tg-bg' : 'bg-tg-section'">
    <span class="whitespace-nowrap">{{ text }}</span>
    <svg viewBox="0 0 24 24" class="h-3.5 w-3.5 opacity-60" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
    <select v-model="model" :aria-label="label" class="absolute inset-0 h-full w-full cursor-pointer appearance-none opacity-0">
      <option value="">{{ placeholder }}</option>
      <option v-for="o in shown" :key="o.value" :value="o.value">{{ o.label }}</option>
    </select>
  </span>
</template>
