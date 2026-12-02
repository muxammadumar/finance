// Pure geometry for the small charts (DailyStrip). Auto-imported by Nuxt.

const NICE_STEPS = [1, 2, 2.5, 5, 10]
const EMPTY_SCALE = 100_000

/** Smallest round number at or above the largest value, so the top tick clears it. */
export function niceTop(values: readonly number[]): number {
  const max = Math.max(0, ...values)
  if (max === 0) return EMPTY_SCALE
  const magnitude = 10 ** Math.floor(Math.log10(max))
  const step = NICE_STEPS.find((s) => s * magnitude >= max) ?? 10
  return step * magnitude
}

/** The 1-based day whose slot lies under *x* (plot units), clamped to the plot. */
export function dayAtX(x: number, plotWidth: number, days: number): number {
  const day = Math.floor((x / plotWidth) * days) + 1
  return Math.min(days, Math.max(1, day))
}

/** Running total: [10, 0, 5] -> [10, 10, 15]; only the first *upTo* days when given. */
export function cumulative(values: readonly number[], upTo: number = values.length): number[] {
  return values.slice(0, upTo).reduce<number[]>((sums, value, i) => [...sums, (sums[i - 1] ?? 0) + value], [])
}

const round1 = (n: number) => Math.round(n * 10) / 10

/** "M0,10L5,2…" through the points, for an SVG <path>. */
export function linePath(points: readonly (readonly [number, number])[]): string {
  return points.map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${round1(x)},${round1(y)}`).join('')
}
