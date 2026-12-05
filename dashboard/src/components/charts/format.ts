// Number formatting for stats views. null means "no data" and shows as an en dash.
export const DASH = '–'

export function minutes(value: number | null | undefined): string {
  return value == null ? DASH : value.toFixed(1)
}

export function percent(share: number | null | undefined): string {
  return share == null ? DASH : `${Math.round(share * 100)} %`
}

export function whole(value: number): string {
  return String(value)
}
