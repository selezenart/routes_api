import { useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { Period } from '../../api/client'

const DATE = /^\d{4}-\d{2}-\d{2}$/

/** Today in Europe/Berlin as YYYY-MM-DD. */
export function berlinToday(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Berlin' }).format(now)
}

/** Date `days` before `iso` (calendar arithmetic, no timezone involved). */
export function shiftDate(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d - days)).toISOString().slice(0, 10)
}

/** Period from the URL (`from`, `to`); empty means the API default (7 days). */
export function usePeriod(): [Period, (next: Period) => void] {
  const [params, setParams] = useSearchParams()
  const from = params.get('from') ?? ''
  const to = params.get('to') ?? ''
  const period = useMemo<Period>(
    () => ({
      from: DATE.test(from) ? from : undefined,
      to: DATE.test(to) ? to : undefined,
    }),
    [from, to],
  )
  const set = (next: Period) => {
    const copy = new URLSearchParams(params)
    for (const key of ['from', 'to'] as const) {
      if (next[key]) copy.set(key, next[key])
      else copy.delete(key)
    }
    setParams(copy)
  }
  return [period, set]
}

/** Query string to carry the period into links, e.g. "?from=2026-01-01". */
export function periodQuery(period: Period): string {
  const p = new URLSearchParams()
  if (period.from) p.set('from', period.from)
  if (period.to) p.set('to', period.to)
  const s = p.toString()
  return s ? `?${s}` : ''
}
