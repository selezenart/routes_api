// One number style for the whole dashboard. null means "no data" and shows as an en dash.
export const DASH = '–'

/** Minutes with unit and one decimal: "5.0 min". */
export function minutes(value: number | null | undefined): string {
  return value == null ? DASH : `${value.toFixed(1)} min`
}

/** Minutes without unit, for table cells whose header says "(min)": "5.0". */
export function minutesValue(value: number | null | undefined): string {
  return value == null ? DASH : value.toFixed(1)
}

/** Share 0..1 as a whole percent: "67%". */
export function percent(share: number | null | undefined): string {
  return share == null ? DASH : `${Math.round(share * 100)}%`
}

/** Travel time: "45 min", "2 h", "1 h 51 min". */
export function duration(total: number): string {
  const h = Math.floor(total / 60)
  const m = Math.round(total % 60)
  if (h === 0) return `${m} min`
  return m === 0 ? `${h} h` : `${h} h ${m} min`
}

export function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}
