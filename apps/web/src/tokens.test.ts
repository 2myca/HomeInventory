// @vitest-environment node
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

// Read the actual declarations, bypassing Vitest's CSS module stub.
const tokens = readFileSync(new URL('./tokens.css', import.meta.url), 'utf8')

const declarations = new Map(
  Array.from(tokens.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g), ([, name, value]) => [name, value.trim()]),
)

function resolveHex(name: string, visited = new Set<string>()): string {
  if (/^#[\da-f]{6}$/i.test(name)) return name
  if (visited.has(name)) throw new Error(`Circular token alias: ${name}`)
  visited.add(name)
  const value = declarations.get(name)
  if (!value) throw new Error(`Missing colour token: ${name}`)
  const alias = /^var\((--[\w-]+)\)$/.exec(value)
  if (alias) return resolveHex(alias[1], visited)
  if (!/^#[\da-f]{6}$/i.test(value)) throw new Error(`Expected hex colour for ${name}, got ${value}`)
  return value
}

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((offset) => {
    const channel = parseInt(hex.slice(offset, offset + 2), 16) / 255
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
}

function contrast(foreground: string, background: string): number {
  const a = luminance(resolveHex(foreground))
  const b = luminance(resolveHex(background))
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
}

describe('Comb WCAG AA colour pairs', () => {
  it.each([
    ['ink on surface', '--color-ink', '--color-surface'],
    ['ink on card', '--color-ink', '--color-card'],
    ['white on primary', '#FFFFFF', '--color-primary'],
    ['ink on scan', '--color-ink', '--color-scan'],
    ['ink on pack', '--color-ink', '--color-pack'],
    ['ink on celebrate', '--color-ink', '--color-celebrate'],
    ['primary on scan', '--color-primary', '--color-scan'],
    ['secondary on surface', '--color-secondary', '--color-surface'],
    ['secondary on card', '--color-secondary', '--color-card'],
    ['white on danger', '#FFFFFF', '--color-danger'],
  ])('%s meets 4.5:1', (pair, foreground, background) => {
    const ratio = contrast(foreground, background)
    expect(ratio, `${pair}: ${ratio.toFixed(2)}:1 (minimum 4.5:1)`).toBeGreaterThanOrEqual(4.5)
  })

  it.each([
    ['--bg', '--color-surface'],
    ['--surface', '--color-card'],
    ['--surface-muted', '--color-surface-muted'],
    ['--ink', '--color-ink'],
    ['--muted', '--color-secondary'],
    ['--line', '--color-border'],
    ['--forest', '--color-primary'],
    ['--forest-hover', '--color-primary-hover'],
    ['--sage-active', '--color-nav-active'],
    ['--lime', '--color-scan'],
    ['--lime-hover', '--color-scan-hover'],
    ['--danger', '--color-danger'],
  ])('%s remains an alias of %s', (legacy, semantic) => {
    expect(declarations.get(legacy)).toBe(`var(${semantic})`)
    expect(resolveHex(legacy)).toBe(resolveHex(semantic))
  })
})
