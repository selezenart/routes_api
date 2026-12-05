import { describe, expect, it } from 'vitest'
import { DASH, duration, minutes, minutesValue, percent, plural } from './format'

describe('format', () => {
  it('shows minutes with one decimal and a unit', () => {
    expect(minutes(5)).toBe('5.0 min')
    expect(minutes(7.66)).toBe('7.7 min')
    expect(minutes(null)).toBe(DASH)
    expect(minutesValue(5)).toBe('5.0')
    expect(minutesValue(undefined)).toBe(DASH)
  })

  it('shows shares as whole percent without a space', () => {
    expect(percent(0.667)).toBe('67%')
    expect(percent(0)).toBe('0%')
    expect(percent(null)).toBe(DASH)
  })

  it('shows durations in hours and minutes', () => {
    expect(duration(45)).toBe('45 min')
    expect(duration(120)).toBe('2 h')
    expect(duration(111)).toBe('1 h 51 min')
  })

  it('pluralises', () => {
    expect(plural(1, 'run', 'runs')).toBe('1 run')
    expect(plural(3, 'run', 'runs')).toBe('3 runs')
  })
})
