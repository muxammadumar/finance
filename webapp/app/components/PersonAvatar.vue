<script setup lang="ts">
// A person's initial on a pale tint of their own hue: identity, not data.
const props = defineProps<{ name: string }>()

const hue = computed(() => {
  let hash = 0
  for (const char of props.name.toLowerCase()) hash = (hash * 31 + char.charCodeAt(0)) % 360
  return hash
})
</script>

<template>
  <span class="grid h-9 w-9 shrink-0 place-items-center rounded-full text-[15px] font-semibold"
        :style="{ background: `hsl(${hue} 60% 55% / 0.16)`, color: `hsl(${hue} 55% var(--avatar-ink))` }"
        aria-hidden="true">
    {{ name.trim().charAt(0).toUpperCase() }}
  </span>
</template>
