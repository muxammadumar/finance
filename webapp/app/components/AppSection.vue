<script setup lang="ts">
// A titled block: sentence-case title (with an optional link, or any action
// in the #action slot, on the right), then one surface in Telegram's section colour.
defineProps<{ title?: string, linkTo?: string, linkLabel?: string, footer?: string }>()
</script>

<template>
  <section class="mx-4 mb-6">
    <div v-if="title" class="mb-2 flex items-baseline justify-between px-1">
      <h2 class="text-[17px] font-semibold">{{ title }}</h2>
      <NuxtLink v-if="linkTo" :to="linkTo" class="-my-3 -mr-2 min-w-11 px-2 py-3 text-right text-[14px] font-medium text-ink">{{ linkLabel ?? 'All' }}</NuxtLink>
      <slot v-else name="action" />
    </div>
    <div class="overflow-hidden rounded-[var(--radius-card)] bg-tg-section">
      <slot />
    </div>
    <p v-if="footer" class="px-1 pt-2 text-[13px] text-muted">{{ footer }}</p>
  </section>
</template>
