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

export function toParams(q: ConnectionQuery): URLSearchParams {
  const p = new URLSearchParams({ from: q.from_eva, to: q.to_eva, at: q.depart_after })
  if (q.day) p.set('day', q.day)
  if (q.via_eva) p.set('via', q.via_eva)
  if (q.max_minutes !== undefined) p.set('max', String(q.max_minutes))
  if (q.from) p.set('start', q.from)
  if (q.to) p.set('end', q.to)
  return p
}

/** Null when the params do not describe a runnable search. */
export function fromParams(p: URLSearchParams): ConnectionQuery | null {
  const from = p.get('from')
  const to = p.get('to')
  const at = p.get('at')
  if (!from || !to || !at || !isTime(at) || from === to) return null
  const q: ConnectionQuery = {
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
  const start = p.get('start')
  const end = p.get('end')
  if (start && DATE.test(start)) q.from = start
  if (end && DATE.test(end)) q.to = end
  return q
}
