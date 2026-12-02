<script setup lang="ts">
const { webApp, inTelegram } = useTelegram()

onMounted(() => {
  webApp?.ready()
  webApp?.expand()
  // Telegram supplies the theme colors; the CSS fallbacks are only for outside it.
  if (inTelegram) document.documentElement.dataset.tg = ''
  document.documentElement.dataset.scheme = webApp?.colorScheme ?? 'light'
})
</script>

<template>
  <div class="min-h-dvh pb-[calc(64px+env(safe-area-inset-bottom))]">
    <div v-if="!inTelegram" class="mx-3 mt-6 rounded-xl bg-tg-section p-5 text-center">
      <div class="text-[17px] font-semibold">Open this from the Telegram bot</div>
      <p class="mt-1 text-[14px] text-tg-hint">Use the menu button in the finance bot chat.</p>
    </div>
    <template v-else>
      <NuxtPage />
      <TabBar />
    </template>
  </div>
</template>
