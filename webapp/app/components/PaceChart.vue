<script setup lang="ts">
// Spending through the month as a running total: this month in the one hue,
// last month in grey for comparison, and where this pace ends (dashed).
// Touch or drag to read any day.
const props = defineProps<{
  daily: number[]
  last: number[] | null
  month: string
  /** Today's day in a running month; null for a finished one. */
  today: number | null
  projected: number | null
}>()

const WIDTH = 340
const HEIGHT = 160
const PLOT_RIGHT = 296
const PLOT_TOP = 26
const PLOT_BOTTOM = 136
const READOUT_Y = 12

const days = computed(() => props.daily.length)
const upTo = computed(() => props.today ?? days.value)
const thisRun = computed(() => cumulative(props.daily, upTo.value))
const lastRun = computed(() => (props.last ? cumulative(props.last) : null))
const top = computed(() => niceTop([...thisRun.value, ...(lastRun.value ?? []), props.projected ?? 0]))

const x = (day: number) => ((day - 1) / Math.max(1, days.value - 1)) * PLOT_RIGHT
const y = (value: number) => PLOT_BOTTOM - (value / top.value) * (PLOT_BOTTOM - PLOT_TOP)

const thisPath = computed(() => linePath(thisRun.value.map((v, i) => [x(i + 1), y(v)] as const)))
const lastPath = computed(() =>
  lastRun.value ? linePath(lastRun.value.slice(0, days.value).map((v, i) => [x(i + 1), y(v)] as const)) : '',
)
const projectionPath = computed(() => {
  if (props.projected === null || !thisRun.value.length) return ''
  const end = thisRun.value[thisRun.value.length - 1] ?? 0
  return linePath([[x(upTo.value), y(end)], [x(days.value), y(props.projected)]])
})

const ticks = computed(() => [0, top.value / 2, top.value].map((value) => ({ value, y: y(value) })))
const dayLabels = computed(() => [1, 8, 15, 22, days.value].map((day) => ({ day, x: x(day) })))

const selected = ref<number | null>(null)
watch(() => props.month, () => { selected.value = null })
const shownDay = computed(() => selected.value ?? upTo.value)
const readout = computed(() => {
  const day = shownDay.value
  const name = day === props.today ? 'Today' : `${day} ${monthLabel(props.month).split(' ')[0]}`
  const parts = [`${name} · ${formatCompact(thisRun.value[day - 1] ?? 0, 'UZS')} so far`]
  const before = lastRun.value?.[Math.min(day, lastRun.value.length) - 1]
  if (before !== undefined) parts.push(`last month ${formatCompact(before, 'UZS')}`)
  return parts.join(' · ')
})

const svg = ref<SVGSVGElement | null>(null)
function pick(event: PointerEvent) {
  if (event.type === 'pointermove' && event.pointerType !== 'mouse' && event.buttons === 0) return
  const box = svg.value?.getBoundingClientRect()
  if (!box?.width) return
  const px = ((event.clientX - box.left) / box.width) * WIDTH
  const day = Math.round((px / PLOT_RIGHT) * (days.value - 1)) + 1
  selected.value = Math.min(upTo.value, Math.max(1, day))
}
</script>

<template>
  <figure class="m-0">
    <svg ref="svg" :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" class="block w-full touch-pan-y select-none" aria-hidden="true"
         @pointerdown="pick" @pointermove="pick">
      <text x="0" :y="READOUT_Y" class="num fill-ink text-[12px] font-medium">{{ readout }}</text>
      <g v-for="tick in ticks" :key="tick.value">
        <line x1="0" :x2="PLOT_RIGHT" :y1="tick.y" :y2="tick.y" stroke="currentColor"
              :stroke-opacity="tick.value === 0 ? 0.35 : 0.1" stroke-width="1" />
        <text :x="WIDTH" :y="tick.y + 4" text-anchor="end" class="num fill-muted text-[11px]">{{ formatCompact(tick.value, 'UZS') }}</text>
      </g>
      <path v-if="lastPath" :d="lastPath" fill="none" class="stroke-muted" stroke-width="2" stroke-linejoin="round" stroke-opacity="0.6" />
      <path v-if="projectionPath" :d="projectionPath" fill="none" class="stroke-hue" stroke-width="2" stroke-dasharray="4 4" />
      <path :d="thisPath" fill="none" class="stroke-hue" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />
      <line :x1="x(shownDay)" :x2="x(shownDay)" :y1="PLOT_TOP - 4" :y2="PLOT_BOTTOM" stroke="currentColor" stroke-opacity="0.25" />
      <circle :cx="x(shownDay)" :cy="y(thisRun[shownDay - 1] ?? 0)" r="4" class="fill-hue stroke-tg-section" stroke-width="2" />
      <text v-for="(label, i) in dayLabels" :key="label.day" :x="label.x" :y="HEIGHT - 4"
            :text-anchor="i === 0 ? 'start' : i === dayLabels.length - 1 ? 'end' : 'middle'"
            class="num fill-muted text-[11px]">{{ label.day }}</text>
    </svg>
    <figcaption class="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted">
      <span class="flex items-center gap-1.5"><span class="h-[3px] w-4 rounded-full bg-hue" aria-hidden="true" />This month</span>
      <span v-if="lastPath" class="flex items-center gap-1.5"><span class="h-[3px] w-4 rounded-full bg-muted/60" aria-hidden="true" />Last month</span>
      <span v-if="projectionPath" class="flex items-center gap-1.5">
        <span class="w-4 border-t-2 border-dashed border-hue" aria-hidden="true" />At this pace
      </span>
    </figcaption>
    <table class="sr-only">
      <caption>Spending so far, day by day, in {{ monthLabel(month) }}</caption>
      <tbody>
        <tr v-for="(value, i) in thisRun" :key="i">
          <th scope="row">{{ i + 1 }}</th>
          <td>{{ formatCompact(value, 'UZS') }}</td>
        </tr>
      </tbody>
    </table>
  </figure>
</template>
