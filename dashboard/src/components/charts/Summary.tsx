import { minutesValue as minutes, percent } from '../../lib/format'

interface Numbers {
  stops: number
  cancelled: number
  on_time_share: number | null
  avg_delay_minutes: number | null
}

/** Headline numbers as a definition list. */
export default function Summary({ data }: { data: Numbers }) {
  const items: [string, string][] = [
    ['Stops', String(data.stops)],
    ['On time', percent(data.on_time_share)],
    ['Average delay (min)', minutes(data.avg_delay_minutes)],
    ['Cancelled', String(data.cancelled)],
  ]
  return (
    <dl className="summary">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}
