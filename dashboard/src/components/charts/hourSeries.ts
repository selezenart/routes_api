import type { HourStats } from '../../api/client'

export type HourPoint = Partial<HourStats> & { hour: number; delay: number | null }

/** All 24 hours in order; hours without stops or without an average get no bar (null). */
export function hourSeries(hours: HourStats[]): HourPoint[] {
  const byHour = new Map(hours.map((h) => [h.hour, h]))
  return Array.from({ length: 24 }, (_, hour) => {
    const row = byHour.get(hour)
    return row ? { ...row, delay: row.avg_delay_minutes ?? null } : { hour, delay: null }
  })
}
