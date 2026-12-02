<script setup lang="ts">
// A Telegram-style grouped section: small header, rounded card, optional footer.
defineProps<{ title?: string, footer?: string }>()
</script>

<template>
  <section class="mx-3 mb-5">
    <h2 v-if="title" class="px-4 pb-1.5 text-[13px] font-medium uppercase tracking-wide text-tg-header">
      {{ title }}
    </h2>
    <div class="overflow-hidden rounded-xl bg-tg-section">
      <slot />
    </div>
    <p v-if="footer" class="px-4 pt-1.5 text-[13px] text-tg-hint">
      {{ footer }}
    </p>
  </section>
</template>
