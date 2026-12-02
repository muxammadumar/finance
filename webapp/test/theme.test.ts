import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const css = readFileSync(new URL('../app/assets/css/main.css', import.meta.url), 'utf8')

/** The stylesheet with every `@layer … { … }` block cut out. */
function unlayered(source: string): string {
  let out = ''
  let i = 0
  while (i < source.length) {
    const start = source.indexOf('@layer', i)
    if (start === -1) return out + source.slice(i)
    out += source.slice(i, start)
    let depth = 0
    let j = source.indexOf('{', start)
    for (; j < source.length; j++) {
      if (source[j] === '{') depth++
      if (source[j] === '}' && --depth === 0) break
    }
    i = j + 1
  }
  return out
}

describe('main.css cascade', () => {
  // Unlayered rules beat Tailwind's utilities, so `bg-*` or `w-24` on a field
  // silently lost (History filters had no surface, a debt amount input
  // collapsed to 24px).
  it('keeps element and component rules inside a layer', () => {
    const outside = unlayered(css)
    for (const selector of ['input', 'select', 'button', '.field', '.btn-primary', '.field-label']) {
      expect(outside, selector).not.toMatch(new RegExp(`(^|[\\s,}])${selector.replace('.', '\\.')}[\\s,{:]`))
    }
  })
})

// ---------------------------------------------------------------------------
// Muted text contrast in Telegram's default themes
// ---------------------------------------------------------------------------

type Rgb = [number, number, number]

const hex = (value: string): Rgb => [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16)) as Rgb
const channel = (v: number) => {
  const s = v / 255
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
}
const luminance = ([r, g, b]: Rgb) => 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
const contrast = (a: Rgb, b: Rgb) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (hi + 0.05) / (lo + 0.05)
}
const mix = (a: Rgb, b: Rgb, share: number): Rgb => a.map((v, i) => v * share + b[i]! * (1 - share)) as Rgb

// hint, text, and the two surfaces muted text sits on (section and page).
const TELEGRAM_THEMES = {
  'iOS light': { hint: '#8e8e93', text: '#000000', surfaces: ['#ffffff', '#efeff4'] },
  'iOS dark': { hint: '#98989e', text: '#ffffff', surfaces: ['#2c2c2e', '#1c1c1d'] },
  'Web light': { hint: '#707579', text: '#000000', surfaces: ['#ffffff', '#f4f4f5'] },
  'Web dark': { hint: '#aaaaaa', text: '#ffffff', surfaces: ['#212121', '#0f0f0f'] },
}

describe('muted text', () => {
  const match = css.match(/--color-muted:\s*color-mix\(in srgb,\s*var\(--color-tg-hint\)\s*(\d+)%,\s*var\(--color-tg-text\)\)/)

  it('is Telegram\'s hint pulled toward the text colour', () => {
    expect(match).not.toBeNull()
  })

  for (const [name, theme] of Object.entries(TELEGRAM_THEMES)) {
    it(`reads at 4.5:1 or more in ${name}`, () => {
      const share = Number(match?.[1]) / 100
      const muted = mix(hex(theme.hint), hex(theme.text), share)
      for (const surface of theme.surfaces) {
        expect(contrast(muted, hex(surface)), surface).toBeGreaterThanOrEqual(4.5)
      }
    })
  }
})
