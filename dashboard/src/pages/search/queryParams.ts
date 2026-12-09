// The search query lives in the URL so it can be shared and the back button works.
import type { ConnectionQuery, DayType } from '../../api/client'

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/
const DATE = /^\d{4}-\d{2}-\d{2}$/

export function isTime(value: string): boolean {
  return TIME.test(value)
}

const BERLIN = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Europe/Berlin',
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** Current time (HH:MM) and day type in Berlin, where the timetable data lives. */
export function berlinNow(now: Date = new Date()): { time: string; dayType: DayType } {
  const parts = BERLIN.formatToParts(now)
  const get = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)?.value ?? ''
  const weekday = get('weekday')
  return {
    time: `${get('hour')}:${get('minute')}`,
    dayType: weekday === 'Sat' || weekday === 'Sun' ? 'weekend' : 'weekday',
  }
}

export function todayDayType(now: Date = new Date()): DayType {
  return berlinNow(now).dayType
}

/** Whole minutes from 1 to 1440 (one day), as the API accepts. */
export function isMaxMinutes(value: string): boolean {
  return /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= 1440
}

/** The API accepts max_transfers; client.ts's ConnectionQuery does not list it yet. */
export type SearchQuery = ConnectionQuery & { max_transfers?: number }

export const DEFAULT_CHANGES = 1

const toMinutes = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
const fromMinutes = (m: number) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`

/** One minute after a departure (HH:MM); null when that would pass 23:59. */
export function laterTime(time: string): string | null {
  const m = toMinutes(time) + 1
  return m > 23 * 60 + 59 ? null : fromMinutes(m)
}

/** Three hours (the API window) before a departure, not before 00:00. */
export function earlierTime(time: string): string {
  return fromMinutes(Math.max(0, toMinutes(time) - 180))
}

/**
 * Earlier/Later targets for shown departures. The API window can run past midnight, so departures
 * are ordered by minutes after `base`, not as strings. Null when the target would leave the day
 * (Later past 23:59) or not move the search (Earlier already at `base`).
 */
export function stepTimes(base: string, departures: string[]): { earlier: string | null; later: string | null } {
  const b = toMinutes(base)
  const abs = departures.map((t) => b + ((toMinutes(t) - b + 1440) % 1440))
  if (abs.length === 0) return { earlier: null, later: laterWindow(base) }
  const later = Math.max(...abs) + 1
  const earlier = Math.max(0, Math.min(...abs) - 180)
  return {
    earlier: earlier === b ? null : fromMinutes(earlier),
    later: later > 23 * 60 + 59 ? null : fromMinutes(later),
  }
}

/** Three hours after a time; null when that would pass 23:59. */
export function laterWindow(time: string): string | null {
  const m = toMinutes(time) + 180
  return m > 23 * 60 + 59 ? null : fromMinutes(m)
}

export function toParams(q: SearchQuery): URLSearchParams {
  const p = new URLSearchParams({ from: q.from_eva, to: q.to_eva, at: q.depart_after })
  if (q.day) p.set('day', q.day)
  if (q.via_eva) p.set('via', q.via_eva)
  if (q.max_minutes !== undefined) p.set('max', String(q.max_minutes))
  if (q.max_transfers !== undefined && q.max_transfers !== DEFAULT_CHANGES) p.set('changes', String(q.max_transfers))
  if (q.from) p.set('start', q.from)
  if (q.to) p.set('end', q.to)
  return p
}

/** Null when the params do not describe a runnable search. */
export function fromParams(p: URLSearchParams): SearchQuery | null {
  const from = p.get('from')
  const to = p.get('to')
  const at = p.get('at')
  if (!from || !to || !at || !isTime(at) || from === to) return null
  const q: SearchQuery = {
    from_eva: from,
    to_eva: to,
    depart_after: at,
    day: p.get('day') === 'weekend' ? 'weekend' : 'weekday',
  }
  const via = p.get('via')
  if (via && (via === from || via === to)) return null
  if (via) q.via_eva = via
  const max = p.get('max')
  if (max !== null && max !== '') {
    if (!isMaxMinutes(max)) return null
    q.max_minutes = Number(max)
  }
  const changes = p.get('changes')
  if (changes !== null && changes !== '') {
    if (!/^[0-2]$/.test(changes)) return null
    q.max_transfers = Number(changes)
  }
  const start = p.get('start')
  const end = p.get('end')
  if (start && DATE.test(start)) q.from = start
  if (end && DATE.test(end)) q.to = end
  return q
}
