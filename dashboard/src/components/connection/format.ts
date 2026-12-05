export const NA = 'n/a'

export function pct(share: number | null | undefined): string {
  return share == null ? NA : `${Math.round(share * 100)}%`
}

export function minutes(value: number | null | undefined): string {
  return value == null ? NA : `${Math.round(value * 10) / 10} min`
}

export function duration(total: number): string {
  const h = Math.floor(total / 60)
  const m = Math.round(total % 60)
  if (h === 0) return `${m} min`
  return m === 0 ? `${h} h` : `${h} h ${m} min`
}

export function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}
