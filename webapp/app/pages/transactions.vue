<script setup lang="ts">
// Transactions: month, search and filters; tap one to edit it in a sheet.
import type { Transaction, TransactionFilters } from '~/types/finance'
import type { TxType } from '~/utils/money'

const route = useRoute()
const month = useState('month', () => currentMonth())
const finance = useFinance()
const { data: meta } = useMeta()

const query = ref('')
const type = ref<TxType | ''>('')
const card = ref('')
const category = ref(typeof route.query.category === 'string' ? route.query.category : '')

const items = ref<Transaction[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const error = ref('')
const selected = ref<Transaction | null>(null)

const SEARCH_DELAY_MS = 300
let searchTimer: ReturnType<typeof setTimeout> | undefined

function filters(): TransactionFilters {
  return {
    month: month.value,
    q: query.value.trim() || undefined,
    type: type.value || undefined,
    card: card.value || undefined,
    category: category.value || undefined,
    page: page.value,
  }
}

async function load(append = false) {
  loading.value = true
  error.value = ''
  try {
    const result = await finance.transactions(filters())
    items.value = append ? [...items.value, ...result.transactions] : result.transactions
    total.value = result.total
  } catch (e: unknown) {
    error.value = apiError(e)
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function loadMore() {
  page.value += 1
  load(true)
}

watch([month, type, card, category], reload)
watch(query, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(reload, SEARCH_DELAY_MS)
})
onMounted(reload)
onUnmounted(() => clearTimeout(searchTimer))

function onChanged(updated: Transaction) {
  items.value = items.value.map((t) => (t.id === updated.id ? updated : t))
  selected.value = updated
}

const groups = computed(() => groupByDay(items.value))
const allCategories = computed(() => {
  const m = meta.value
  return m ? ['Uncategorized', ...new Set([...m.expense_categories, ...m.income_categories])] : []
})
</script>

<template>
  <div class="pt-4">
    <header class="mb-4 flex items-center justify-between px-5">
      <div>
        <h1 class="text-[24px] font-semibold tracking-[-0.02em]">History</h1>
        <p class="num text-[14px] text-muted">{{ monthLabel(month) }} · {{ total }} transactions</p>
      </div>
      <MonthSwitcher v-model="month" />
    </header>

    <div class="mx-3 mb-3 space-y-2">
      <input v-model="query" type="search" placeholder="Search merchant, note, category"
             class="w-full rounded-xl bg-tg-section px-4 py-2.5">
      <div class="flex gap-2 overflow-x-auto text-[14px]">
        <select v-model="type" class="rounded-full bg-tg-section px-3 py-1.5 text-[14px]">
          <option value="">All</option>
          <option value="debit">Money out</option>
          <option value="credit">Money in</option>
        </select>
        <select v-model="card" class="rounded-full bg-tg-section px-3 py-1.5 text-[14px]">
          <option value="">All accounts</option>
          <option v-for="a in meta?.accounts ?? []" :key="a.name" :value="a.name">{{ a.label }}</option>
        </select>
        <select v-model="category" class="rounded-full bg-tg-section px-3 py-1.5 text-[14px]">
          <option value="">All categories</option>
          <option v-for="c in allCategories" :key="c" :value="c">{{ c }}</option>
        </select>
      </div>
    </div>

    <p v-if="error" class="mx-4 mb-3 text-tg-destructive">{{ error }}</p>
    <p v-if="!loading && items.length === 0 && !error" class="mx-4 py-8 text-center text-muted">Nothing found.</p>

    <AppSection v-for="group in groups" :key="group.day" :title="dayLabel(group.day)">
      <div v-for="tx in group.items" :key="tx.id" class="border-b border-tg-separator last:border-0">
        <TxRow :tx="tx" @select="selected = $event" />
      </div>
    </AppSection>

    <div v-if="items.length < total" class="px-3 pb-4">
      <button class="w-full rounded-xl bg-tg-section py-3 text-tg-link" :disabled="loading" @click="loadMore">
        {{ loading ? 'Loading…' : `Show more (${total - items.length})` }}
      </button>
    </div>

    <TxSheet v-if="selected && meta" :tx="selected" :meta="meta" @close="selected = null" @changed="onChanged" />
  </div>
</template>
