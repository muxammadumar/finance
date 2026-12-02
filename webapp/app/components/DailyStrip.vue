<script setup lang="ts">
// The month as one column per day. Spent days in ink, today in the one hue,
// days still to come left empty; a real y-scale on the right. Touch or drag
// across it to read any day; the readout above shows today until then.
const props = defineProps<{ totals: number[], month: string }>()

const WIDTH = 340
const HEIGHT = 136
const PLOT_RIGHT = 300
const PLOT_TOP = 26
const PLOT_BOTTOM = 112
const READOUT_Y = 12
const GAP = 2
const BAR_RADIUS = 2

const today = computed(() => {
  const now = new Date()
  return props.month === currentMonth(now) ? now.getDate() : null
})
const lastDay = computed(() => today.value ?? props.totals.length)
const selected = ref<number | null>(null)
watch(() => props.month, () => { selected.value = null })

const top = computed(() => niceTop(props.totals))
const barWidth = computed(() => (PLOT_RIGHT - GAP * (props.totals.length - 1)) / props.totals.length)
const slotX = (day: number) => (day - 1) * (barWidth.value + GAP)

/** A bar whose top corners are rounded and whose foot sits square on the baseline. */
function barPath(x: number, height: number): string {
  const r = Math.min(BAR_RADIUS, barWidth.value / 2, height)
  const w = barWidth.value
  const y = PLOT_BOTTOM - height
  return `M${x},${PLOT_BOTTOM}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${PLOT_BOTTOM}Z`
}

const bars = computed(() =>
  props.totals.map((total, i) => {
    const day = i + 1
    const height = (total / top.value) * (PLOT_BOTTOM - PLOT_TOP)
    return {
      day,
      path: barPath(slotX(day), height),
      height,
      isToday: day === today.value,
      isFuture: day > lastDay.value,
    }
  }),
)

const ticks = computed(() => [0, top.value / 2, top.value].map((value) => ({
  value,
  y: PLOT_BOTTOM - (value / top.value) * (PLOT_BOTTOM - PLOT_TOP),
})))

const dayLabels = computed(() => [1, 8, 15, 22, props.totals.length].map((day) => ({
  day,
  x: slotX(day) + barWidth.value / 2,
})))

const shownDay = computed(() => selected.value ?? today.value)
const readout = computed(() => {
  const day = shownDay.value
  if (day === null) return ''
  const amount = formatCompact(props.totals[day - 1] ?? 0, 'UZS')
  const name = day === today.value ? 'Today' : `${day} ${monthLabel(props.month).split(' ')[0]}`
  return `${name} · ${amount}`
})

const svg = ref<SVGSVGElement | null>(null)

function pick(event: PointerEvent) {
  if (event.type === 'pointermove' && event.pointerType !== 'mouse' && event.buttons === 0) return
  const box = svg.value?.getBoundingClientRect()
  if (!box?.width) return
  const x = ((event.clientX - box.left) / box.width) * WIDTH
  selected.value = Math.min(lastDay.value, dayAtX(x, PLOT_RIGHT, props.totals.length))
}

const spentDays = computed(() =>
  props.totals.map((total, i) => ({ day: i + 1, total })).filter((d) => d.total > 0),
)
</script>

<template>
  <figure class="m-0">
    <svg ref="svg" :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" class="block w-full touch-pan-y select-none" aria-hidden="true"
         @pointerdown="pick" @pointermove="pick">
      <text v-if="readout" x="0" :y="READOUT_Y" class="num fill-ink text-[12px] font-medium">{{ readout }}</text>
      <g v-for="tick in ticks" :key="tick.value">
        <line x1="0" :x2="PLOT_RIGHT" :y1="tick.y" :y2="tick.y" stroke="currentColor"
              :stroke-opacity="tick.value === 0 ? 0.35 : 0.1" stroke-width="1" />
        <text :x="WIDTH" :y="tick.y + 4" text-anchor="end" class="num fill-muted text-[11px]">
          {{ formatCompact(tick.value, 'UZS') }}
        </text>
      </g>
      <line v-if="selected !== null" :x1="slotX(selected) + barWidth / 2" :x2="slotX(selected) + barWidth / 2"
            :y1="PLOT_TOP - 4" :y2="PLOT_BOTTOM" stroke="currentColor" stroke-opacity="0.3" stroke-width="1" />
      <template v-for="bar in bars" :key="bar.day">
        <path v-if="!bar.isFuture && bar.height > 0" :d="bar.path"
              :class="bar.isToday ? 'fill-hue' : 'fill-ink'"
              :fill-opacity="bar.isToday || selected === null || selected === bar.day ? 1 : 0.55" />
      </template>
      <text v-for="label in dayLabels" :key="label.day" :x="label.x" :y="HEIGHT - 4" text-anchor="middle"
            class="num fill-muted text-[11px]">{{ label.day }}</text>
    </svg>
    <!-- The same numbers for screen readers. -->
    <table class="sr-only">
      <caption>Spending per day in {{ monthLabel(month) }}</caption>
      <tbody>
        <tr v-for="d in spentDays" :key="d.day">
          <th scope="row">{{ d.day }}</th>
          <td>{{ formatCompact(d.total, 'UZS') }}</td>
        </tr>
      </tbody>
    </table>
  </figure>
</template>
