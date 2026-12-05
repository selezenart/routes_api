// The search query lives in the URL so it can be shared and the back button works.
import type { ConnectionQuery, DayType } from '../../api/client'

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/
const DATE = /^\d{4}-\d{2}-\d{2}$/

export function isTime(value: string): boolean {
  return TIME.test(value)
}

export function todayDayType(now: Date = new Date()): DayType {
  const d = now.getDay()
  return d === 0 || d === 6 ? 'weekend' : 'weekday'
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
  if (via && via !== from && via !== to) q.via_eva = via
  const max = Number(p.get('max'))
  if (p.get('max') && Number.isInteger(max) && max > 0) q.max_minutes = max
  const start = p.get('start')
  const end = p.get('end')
  if (start && DATE.test(start)) q.from = start
  if (end && DATE.test(end)) q.to = end
  return q
}
