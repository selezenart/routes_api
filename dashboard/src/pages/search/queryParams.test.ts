import { describe, expect, it } from 'vitest'
import { berlinNow, earlierTime, fromParams, laterTime, isMaxMinutes, todayDayType, toParams } from './queryParams'

const params = (s: string) => new URLSearchParams(s)

describe('Berlin defaults', () => {
  it('uses Berlin time, not the browser clock', () => {
    // Fri 2026-12-04 23:30 UTC is Sat 00:30 in Berlin (CET, UTC+1)
    const now = new Date('2026-12-04T23:30:00Z')
    expect(berlinNow(now)).toEqual({ time: '00:30', dayType: 'weekend' })
    expect(todayDayType(now)).toBe('weekend')
  })

  it('handles summer time', () => {
    // Mon 2026-07-06 06:15 UTC is 08:15 in Berlin (CEST, UTC+2)
    expect(berlinNow(new Date('2026-07-06T06:15:00Z'))).toEqual({ time: '08:15', dayType: 'weekday' })
  })
})

describe('max minutes', () => {
  it('accepts whole minutes from 1 to 1440', () => {
    expect(isMaxMinutes('1')).toBe(true)
    expect(isMaxMinutes('1440')).toBe(true)
    expect(isMaxMinutes('0')).toBe(false)
    expect(isMaxMinutes('1441')).toBe(false)
    expect(isMaxMinutes('90.5')).toBe(false)
    expect(isMaxMinutes('')).toBe(false)
  })
})

describe('fromParams', () => {
  const base = 'from=8000261&to=8000284&at=08:00'

  it('reads a valid search', () => {
    expect(fromParams(params(`${base}&max=120&via=8000260`))).toMatchObject({
      from_eva: '8000261',
      to_eva: '8000284',
      depart_after: '08:00',
      max_minutes: 120,
      via_eva: '8000260',
    })
  })

  it.each([
    ['max over a day', `${base}&max=2000`],
    ['max not a number', `${base}&max=abc`],
    ['via equal to from', `${base}&via=8000261`],
    ['bad time', 'from=8000261&to=8000284&at=8:00'],
    ['same stations', 'from=8000261&to=8000261&at=08:00'],
  ])('rejects %s so the page can say the link is not valid', (_, query) => {
    expect(fromParams(params(query))).toBeNull()
  })
})

describe('changes param', () => {
  const base = 'from=8000261&to=8000284&at=08:00'

  it('reads 0..2 and omits 1 when writing', () => {
    expect(fromParams(params(`${base}&changes=0`))?.max_transfers).toBe(0)
    expect(fromParams(params(`${base}&changes=2`))?.max_transfers).toBe(2)
    expect(fromParams(params(base))?.max_transfers).toBeUndefined()
    const q = fromParams(params(`${base}&changes=2`))!
    expect(toParams(q).get('changes')).toBe('2')
    expect(toParams({ ...q, max_transfers: 1 }).has('changes')).toBe(false)
    expect(toParams({ ...q, max_transfers: 0 }).get('changes')).toBe('0')
  })

  it('rejects anything else', () => {
    for (const bad of ['3', '-1', 'x', '1.5', '']) {
      const v = fromParams(params(`${base}&changes=${bad}`))
      if (bad === '') expect(v).not.toBeNull()
      else expect(v).toBeNull()
    }
  })
})

describe('time stepping', () => {
  it('later is one minute after the last departure, null past 23:59', () => {
    expect(laterTime('08:59')).toBe('09:00')
    expect(laterTime('23:58')).toBe('23:59')
    expect(laterTime('23:59')).toBeNull()
  })

  it('earlier is 3 h before, floored at 00:00', () => {
    expect(earlierTime('08:30')).toBe('05:30')
    expect(earlierTime('01:10')).toBe('00:00')
  })
})
