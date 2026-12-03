<script setup lang="ts">
// Transactions: month, search and filters; tap one to edit it in a sheet.
import type { Transaction, TransactionFilters } from '~/types/finance'
import type { TxType } from '~/utils/money'

const route = useRoute()
const month = useState('month', () => currentMonth())
const finance = useFinance()
const { data: meta } = useMeta()

const query = ref('')
const type = ref('') // '' (both), or a TxType from the filter chip
const card = ref('')
const category = ref(typeof route.query.category === 'string' ? route.query.category : '')
// Home's "needs a category" link opens the month of the newest such payment.
const monthParam = monthFromQuery(route.query.month)
if (monthParam) month.value = monthParam

const items = ref<Transaction[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(true)
const error = ref('')
const selected = ref<Transaction | null>(null)

const SEARCH_DELAY_MS = 300
let searchTimer: ReturnType<typeof setTimeout> | undefined

const isTxType = (value: string): value is TxType => value === 'debit' || value === 'credit'

const latest = createLatest()

function filters(pageNumber: number): TransactionFilters {
  return {
    month: month.value,
    q: query.value.trim() || undefined,
    type: isTxType(type.value) ? type.value : undefined,
    card: card.value || undefined,
    category: category.value || undefined,
    page: pageNumber,
  }
}

/** Fetch one page; a newer load (other filters, month or search) wins over an older one. */
async function load(pageNumber: number) {
  const isCurrent = latest.next()
  loading.value = true
  error.value = ''
  try {
    const result = await finance.transactions(filters(pageNumber))
    if (!isCurrent()) return
    items.value = pageNumber === 1 ? result.transactions : [...items.value, ...result.transactions]
    total.value = result.total
    page.value = pageNumber
  } catch (e: unknown) {
    if (isCurrent()) error.value = apiError(e)
  } finally {
    if (isCurrent()) loading.value = false
  }
}

function reload() {
  load(1)
}

function loadMore() {
  load(page.value + 1)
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
  if (selected.value?.id === updated.id) selected.value = updated
}

const groups = computed(() => groupByDay(items.value))
const TYPE_OPTIONS = [{ value: 'debit', label: 'Money out' }, { value: 'credit', label: 'Money in' }] as const
const accountOptions = computed(() => (meta.value?.accounts ?? []).map((a) => ({ value: a.name, label: a.label })))
const categoryOptions = computed(() => {
  const m = meta.value
  const names = m ? [UNCATEGORIZED, ...new Set([...m.expense_categories, ...m.income_categories])] : []
  return names.map((name) => ({ value: name, label: name }))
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
             aria-label="Search transactions" class="min-h-11 w-full rounded-xl bg-tg-section px-4">
      <!-- Runs to the screen edges so a chip past the edge reads as "scroll for more". -->
      <div class="-mx-3 flex gap-2 overflow-x-auto px-3 [scrollbar-width:none]">
        <FilterChip v-model="type" :options="TYPE_OPTIONS" placeholder="In and out" label="Money in or out" />
        <FilterChip v-model="card" :options="accountOptions" placeholder="All accounts" label="Account" />
        <FilterChip v-model="category" :options="categoryOptions" placeholder="All categories" label="Category" />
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
      <button class="w-full rounded-xl bg-tg-section py-3 font-medium" :disabled="loading" @click="loadMore">
        {{ loading ? 'Loading…' : `Show more (${total - items.length})` }}
      </button>
    </div>

    <TxSheet v-if="selected && meta" :tx="selected" :meta="meta" @close="selected = null" @changed="onChanged" />
  </div>
</template>
