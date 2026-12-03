<script setup lang="ts">
// Monthly limits per category, in sum. An empty field means no budget; only
// fields that changed are saved, one request each.
import type { BudgetStatus } from '~/types/finance'

const props = defineProps<{ budgets: BudgetStatus[] }>()
const emit = defineEmits<{ close: [], saved: [] }>()

const finance = useFinance()
const { data: meta } = useMeta()
const { successFeedback, errorFeedback } = useTelegram()
const busy = ref(false)
const error = ref('')
useEscapeKey(() => emit('close'))

const current = computed(() => Object.fromEntries(props.budgets.map((b) => [b.category, b.limit])))
// Empty until the category list arrives, so the rows (and the focus) never jump.
const categories = computed(() => (meta.value ? budgetCategories(meta.value.expense_categories, props.budgets) : []))
const inputs = ref<Record<string, string>>(
  Object.fromEntries(props.budgets.map((b) => [b.category, String(b.limit)])),
)
const pending = computed(() => budgetChanges(current.value, inputs.value))

const fields = ref<HTMLInputElement[]>([])
// The list depends on the meta request, which may still be loading.
const stopFocus = watch(() => fields.value[0], (first) => {
  if (!first) return
  first.focus()
  stopFocus()
}, { flush: 'post' })

async function save() {
  const { changes, invalid } = pending.value
  if (invalid.length) {
    error.value = `Can't read the amount for ${invalid.join(', ')}. Use digits, like 1.5m or 300k.`
    return
  }
  busy.value = true
  error.value = ''
  try {
    for (const change of changes) await finance.setBudget(change.category, change.amount)
    successFeedback()
    emit('saved')
  } catch (e: unknown) {
    errorFeedback()
    error.value = apiError(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="fixed inset-0 z-30 flex flex-col justify-end bg-black/40" @click.self="emit('close')">
    <div class="flex max-h-[88vh] flex-col rounded-t-2xl bg-tg-bg pt-5"
         role="dialog" aria-modal="true" aria-labelledby="budget-sheet-title">
      <div class="px-4">
        <h2 id="budget-sheet-title" class="text-[20px] font-semibold">Monthly budgets</h2>
        <p class="mt-1 text-[14px] text-muted">A limit in sum for each category. Leave empty for none.</p>
      </div>
      <ul class="mt-3 min-h-0 flex-1 overflow-y-auto px-4">
        <li v-for="(category, index) in categories" :key="category"
            class="flex items-center justify-between gap-3 border-b border-tg-separator py-1.5 last:border-b-0">
          <label :for="`budget-${index}`" class="min-w-0 flex-1 truncate text-[15px]">{{ category }}</label>
          <input :id="`budget-${index}`" ref="fields" v-model="inputs[category]"
                 inputmode="decimal" autocomplete="off" placeholder="No budget"
                 class="field num w-32 shrink-0 text-right text-[15px]">
        </li>
      </ul>
      <div class="border-t border-tg-separator px-4 pb-[calc(16px+env(safe-area-inset-bottom))] pt-3">
        <p v-if="error" class="mb-2 text-[14px] text-tg-destructive">{{ error }}</p>
        <button class="btn-primary w-full" :disabled="busy || pending.changes.length + pending.invalid.length === 0" @click="save">
          {{ busy ? 'Saving…' : 'Save' }}
        </button>
      </div>
    </div>
  </div>
</template>
