import type { ConnectionSearch } from '../../api/client'
import { plural } from './format'
import ConnectionCard from './ConnectionCard'

/** Up to 3 option cards, the basis line, or the API's message when there are none. */
export default function ConnectionResults({ data }: { data: ConnectionSearch }) {
  if (data.options.length === 0) {
    return <p className="connection-empty">{data.message ?? 'No connections found.'}</p>
  }
  const runs = Math.min(...data.options.flatMap((o) => o.legs.map((l) => l.runs)))
  return (
    <div className="connection-results">
      <p className="connection-basis">
        {`Based on ${plural(runs, 'observed run', 'observed runs')} between ${data.period.start} and ${data.period.end}.`}
      </p>
      {data.options.slice(0, 3).map((o, i) => (
        <ConnectionCard key={i} option={o} index={i} />
      ))}
    </div>
  )
}
