<script setup lang="ts">
// Income against spending, one pair of columns per month (up to six), the
// savings rate above each pair. The month on screen carries the one hue.
// Tap a month to read it.
import type { MonthFlow } from '~/types/finance'

const props = defineProps<{ flows: MonthFlow[], month: string }>()

const WIDTH = 340
const HEIGHT = 170
const PLOT_RIGHT = 296
const PLOT_TOP = 40
const PLOT_BOTTOM = 146
const READOUT_Y = 12
const MAX_BAR = 18
const PAIR_GAP = 3

const top = computed(() => niceTop(props.flows.flatMap((f) => [f.income, f.spending])))
const y = (value: number) => PLOT_BOTTOM - (value / top.value) * (PLOT_BOTTOM - PLOT_TOP)
const slot = computed(() => PLOT_RIGHT / Math.max(1, props.flows.length))
const bar = computed(() => Math.min(MAX_BAR, slot.value * 0.3))

const columns = computed(() => props.flows.map((f, i) => {
  const centre = slot.value * i + slot.value / 2
  return {
    ...f,
    centre,
    incomeX: centre - bar.value - PAIR_GAP / 2,
    spendingX: centre + PAIR_GAP / 2,
    incomeY: y(f.income),
    spendingY: y(f.spending),
    rate: f.savings_rate === null ? '' : `${Math.round(f.savings_rate * 100)}%`,
    label: monthLabel(f.month).slice(0, 3),
    isShown: f.month === props.month,
  }
}))
const ticks = computed(() => [0, top.value / 2, top.value].map((value) => ({ value, y: y(value) })))

const selected = ref<string | null>(null)
const readout = computed(() => {
  const f = props.flows.find((m) => m.month === (selected.value ?? props.month)) ?? props.flows[props.flows.length - 1]
  if (!f) return ''
  return `${monthLabel(f.month).split(' ')[0]} · in ${formatCompact(f.income, 'UZS')} · out ${formatCompact(f.spending, 'UZS')} · ${savedLabel(f.savings_rate)}`
})
</script>

<template>
  <figure class="m-0">
    <svg :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" class="block w-full select-none" aria-hidden="true">
      <text x="0" :y="READOUT_Y" class="num fill-ink text-[12px] font-medium">{{ readout }}</text>
      <g v-for="tick in ticks" :key="tick.value">
        <line x1="0" :x2="PLOT_RIGHT" :y1="tick.y" :y2="tick.y" stroke="currentColor"
              :stroke-opacity="tick.value === 0 ? 0.35 : 0.1" stroke-width="1" />
        <text :x="WIDTH" :y="tick.y + 4" text-anchor="end" class="num fill-muted text-[11px]">{{ formatCompact(tick.value, 'UZS') }}</text>
      </g>
      <g v-for="c in columns" :key="c.month" class="cursor-pointer" @click="selected = c.month">
        <rect :x="c.centre - slot / 2" :y="PLOT_TOP - 16" :width="slot" :height="PLOT_BOTTOM - PLOT_TOP + 36" fill="transparent" />
        <rect :x="c.incomeX" :y="c.incomeY" :width="bar" :height="PLOT_BOTTOM - c.incomeY" rx="2" class="fill-muted" fill-opacity="0.4" />
        <rect :x="c.spendingX" :y="c.spendingY" :width="bar" :height="PLOT_BOTTOM - c.spendingY" rx="2"
              :class="c.isShown ? 'fill-hue' : 'fill-ink'" />
        <text :x="c.centre" :y="Math.min(c.incomeY, c.spendingY) - 6" text-anchor="middle" class="num fill-muted text-[11px]">{{ c.rate }}</text>
        <text :x="c.centre" :y="HEIGHT - 4" text-anchor="middle" class="text-[11px]"
              :class="(selected ?? month) === c.month ? 'fill-ink font-semibold' : 'fill-muted'">{{ c.label }}</text>
      </g>
    </svg>
    <figcaption class="mt-1 flex gap-4 text-[13px] text-muted">
      <span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-[2px] bg-muted/40" aria-hidden="true" />Income</span>
      <span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-[2px] bg-ink" aria-hidden="true" />Spending</span>
      <span>% saved above</span>
    </figcaption>
    <table class="sr-only">
      <caption>Income and spending per month</caption>
      <tbody>
        <tr v-for="f in flows" :key="f.month">
          <th scope="row">{{ monthLabel(f.month) }}</th>
          <td>in {{ formatCompact(f.income, 'UZS') }}, out {{ formatCompact(f.spending, 'UZS') }}, {{ savedLabel(f.savings_rate) }}</td>
        </tr>
      </tbody>
    </table>
  </figure>
</template>
