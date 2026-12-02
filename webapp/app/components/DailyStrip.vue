<script setup lang="ts">
// The month as one column per day. Spent days in ink, today in the one hue,
// days still to come left empty; a real y-scale on the right.
const props = defineProps<{ totals: number[], month: string }>()

const WIDTH = 340
const HEIGHT = 120
const PLOT_RIGHT = 300
const PLOT_TOP = 8
const PLOT_BOTTOM = 96
const GAP = 2
const STEPS = [1, 2, 2.5, 5, 10]

const today = computed(() => {
  const now = new Date()
  return props.month === currentMonth(now) ? now.getDate() : null
})

/** Smallest round number at or above the largest day, so the top tick clears it. */
const top = computed(() => {
  const max = Math.max(...props.totals, 0)
  if (max === 0) return 100_000
  const magnitude = 10 ** Math.floor(Math.log10(max))
  const step = STEPS.find((s) => s * magnitude >= max) ?? 10
  return step * magnitude
})

const barWidth = computed(() => (PLOT_RIGHT - GAP * (props.totals.length - 1)) / props.totals.length)

const bars = computed(() =>
  props.totals.map((total, i) => {
    const day = i + 1
    const height = (total / top.value) * (PLOT_BOTTOM - PLOT_TOP)
    return {
      day,
      x: i * (barWidth.value + GAP),
      y: PLOT_BOTTOM - height,
      height,
      isToday: day === today.value,
      isFuture: today.value !== null && day > today.value,
    }
  }),
)

const ticks = computed(() => [0, top.value / 2, top.value].map((value) => ({
  value,
  y: PLOT_BOTTOM - (value / top.value) * (PLOT_BOTTOM - PLOT_TOP),
})))

const dayLabels = computed(() => [1, 8, 15, 22, props.totals.length].map((day) => ({
  day,
  x: (day - 1) * (barWidth.value + GAP) + barWidth.value / 2,
})))
</script>

<template>
  <svg :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" class="block w-full" role="img"
       :aria-label="`Spending per day in ${monthLabel(month)}`">
    <g v-for="tick in ticks" :key="tick.value">
      <line x1="0" :x2="PLOT_RIGHT" :y1="tick.y" :y2="tick.y" stroke="currentColor"
            :stroke-opacity="tick.value === 0 ? 0.35 : 0.1" stroke-width="1" />
      <text :x="WIDTH" :y="tick.y + 4" text-anchor="end" class="num fill-tg-hint text-[10px]">
        {{ formatCompact(tick.value, 'UZS') }}
      </text>
    </g>
    <template v-for="bar in bars" :key="bar.day">
      <rect v-if="!bar.isFuture && bar.height > 0" :x="bar.x" :y="bar.y" :width="barWidth" :height="bar.height"
            :class="bar.isToday ? 'fill-hue' : 'fill-ink'" :fill-opacity="bar.isToday ? 1 : 0.82">
        <title>{{ bar.day }}: {{ formatCompact(totals[bar.day - 1] ?? 0, 'UZS') }}</title>
      </rect>
    </template>
    <text v-for="label in dayLabels" :key="label.day" :x="label.x" :y="HEIGHT - 6" text-anchor="middle"
          class="num fill-tg-hint text-[10px]">{{ label.day }}</text>
  </svg>
</template>
