import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { HourStats } from '../../api/client'
import { hourSeries, type HourPoint } from './hourSeries'
import { minutesValue as minutes, percent } from '../../lib/format'
import './charts.css'

const HEIGHT = 280

interface TipProps {
  active?: boolean
  payload?: { payload: HourPoint }[]
}

function HourTip({ active, payload }: TipProps) {
  const row = active ? payload?.[0]?.payload : undefined
  if (!row) return null
  return (
    <div className="chart-tip">
      <strong>{String(row.hour).padStart(2, '0')}:00</strong>
      {row.stops === undefined ? (
        <div>No stops</div>
      ) : (
        <>
          <div>Average delay: {minutes(row.avg_delay_minutes)} min</div>
          <div>On time: {percent(row.on_time_share)}</div>
          <div>Stops: {row.stops}</div>
        </>
      )}
    </div>
  )
}

/** Bar chart of average delay per hour (Berlin) with a screen-reader table. */
export default function DelayByHourChart({ hours }: { hours: HourStats[] }) {
  const data = hourSeries(hours)
  const chart = (size?: { width: number; height: number }) => (
    <BarChart data={data} margin={{ top: 8, right: 8, bottom: 24, left: 8 }} {...size}>
      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
      <XAxis
        dataKey="hour"
        stroke="currentColor"
        interval={0}
        tick={{ fontSize: 11 }}
        label={{ value: 'Hour of day (Berlin)', position: 'insideBottom', offset: -12, fill: 'currentColor' }}
      />
      <YAxis
        stroke="currentColor"
        width={48}
        label={{ value: 'Minutes', angle: -90, position: 'insideLeft', fill: 'currentColor' }}
      />
      <Tooltip content={<HourTip />} cursor={{ fill: 'var(--surface)' }} />
      <Bar dataKey="delay" fill="var(--accent)" isAnimationActive={false} />
    </BarChart>
  )
  const summary = `Average delay in minutes by hour of day, ${hours.length} hours with data.`

  return (
    <figure className="chart" aria-label={summary}>
      <div className="chart-box" aria-hidden="true">
        {typeof ResizeObserver === 'undefined' ? (
          chart({ width: 600, height: HEIGHT })
        ) : (
          <ResponsiveContainer width="100%" height={HEIGHT}>
            {chart()}
          </ResponsiveContainer>
        )}
      </div>
      <table className="visually-hidden">
        <caption>{summary}</caption>
        <thead>
          <tr>
            <th scope="col">Hour</th>
            <th scope="col">Average delay (min)</th>
            <th scope="col">On time</th>
            <th scope="col">Stops</th>
          </tr>
        </thead>
        <tbody>
          {hours.map((h) => (
            <tr key={h.hour}>
              <th scope="row">{h.hour}</th>
              <td>{minutes(h.avg_delay_minutes)}</td>
              <td>{percent(h.on_time_share)}</td>
              <td>{h.stops}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  )
}
