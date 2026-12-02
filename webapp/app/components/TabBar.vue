<script setup lang="ts">
// Bottom navigation, like Telegram's own tab bar.
const tabs = [
  { to: '/', label: 'Home', icon: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z' },
  { to: '/transactions', label: 'Transactions', icon: 'M4 6h16M4 12h16M4 18h10' },
  { to: '/debts', label: 'Debts', icon: 'M16 11a4 4 0 1 0-8 0M3 20c1.5-3.5 5-5 9-5s7.5 1.5 9 5' },
  { to: '/add', label: 'Add', icon: 'M12 5v14M5 12h14' },
]
const route = useRoute()

function isActive(to: string): boolean {
  return to === '/' ? route.path === '/' : route.path.startsWith(to)
}
</script>

<template>
  <nav
    class="fixed inset-x-0 bottom-0 z-20 flex border-t border-tg-separator bg-tg-bg pb-[env(safe-area-inset-bottom)]"
  >
    <NuxtLink
      v-for="tab in tabs"
      :key="tab.to"
      :to="tab.to"
      class="flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px]"
      :class="isActive(tab.to) ? 'text-tg-button' : 'text-tg-hint'"
    >
      <svg viewBox="0 0 24 24" class="h-6 w-6" fill="none" stroke="currentColor" stroke-width="2"
           stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path :d="tab.icon" />
      </svg>
      {{ tab.label }}
    </NuxtLink>
  </nav>
</template>
