import { describe, expect, it } from 'vitest'
import { hourSeries } from './hourSeries'

const hour = (h: number, avg: number | null) => ({
  hour: h,
  stops: 10,
  cancelled: 0,
  on_time_share: 0.8,
  avg_delay_minutes: avg,
})

describe('hourSeries', () => {
  it('has all 24 hours so gaps stay visible on the axis', () => {
    const series = hourSeries([hour(1, 3.5), hour(7, 6)])

    expect(series.map((s) => s.hour)).toEqual([...Array(24).keys()])
    expect(series[1].delay).toBe(3.5)
    expect(series[7].delay).toBe(6)
    expect(series[2].delay).toBeNull()
    expect(series[2].stops).toBeUndefined()
  })

  it('draws no bar for an hour without an average delay', () => {
    expect(hourSeries([hour(9, null)])[9].delay).toBeNull()
  })
})
