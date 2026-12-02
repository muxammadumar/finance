<script setup lang="ts">
// Bottom bar with five destinations; the active one in ink, the rest grey.
const tabs = [
  { to: '/', label: 'Home', icon: 'M4 11l8-6 8 6v8a1 1 0 0 1-1 1h-4v-5h-6v5H5a1 1 0 0 1-1-1z' },
  { to: '/transactions', label: 'History', icon: 'M5 7h14M5 12h14M5 17h9' },
  { to: '/stats', label: 'Stats', icon: 'M5 20V11M12 20V5M19 20v-7' },
  { to: '/debts', label: 'Debts', icon: 'M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM16 11a3 3 0 1 0 0-6M3 19c.8-2.6 2.8-4 5-4s4.2 1.4 5 4M15 15c2.2 0 4.2 1.4 5 4' },
  { to: '/add', label: 'Add', icon: 'M12 5v14M5 12h14' },
]
const route = useRoute()
const isActive = (to: string) => (to === '/' ? route.path === '/' : route.path.startsWith(to))
</script>

<template>
  <nav class="fixed inset-x-0 bottom-0 z-20 flex bg-tg-bg pb-[env(safe-area-inset-bottom)] shadow-[0_-1px_0_var(--color-tg-separator)]">
    <NuxtLink v-for="tab in tabs" :key="tab.to" :to="tab.to"
              class="flex flex-1 flex-col items-center gap-1 pb-2 pt-2.5 text-[11px] font-medium"
              :class="isActive(tab.to) ? 'text-ink' : 'text-muted'">
      <svg viewBox="0 0 24 24" class="h-[22px] w-[22px]" fill="none" stroke="currentColor"
           :stroke-width="isActive(tab.to) ? 2.2 : 1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path :d="tab.icon" />
      </svg>
      {{ tab.label }}
    </NuxtLink>
  </nav>
</template>
