import type { ConnectionSearch } from '../../api/client'
import ConnectionCard from './ConnectionCard'

/** Up to 3 option cards, the basis line, or the API's message when there are none. */
export default function ConnectionResults({ data }: { data: ConnectionSearch }) {
  if (data.options.length === 0) {
    return <p className="connection-empty">{data.message ?? 'No connections found.'}</p>
  }
  return (
    <div className="connection-results">
      <p className="connection-basis">
        {`History ${data.period.start} to ${data.period.end}. Each leg shows how many observed runs it is based on.`}
      </p>
      {data.options.slice(0, 3).map((o, i) => (
        <ConnectionCard key={i} option={o} index={i} />
      ))}
    </div>
  )
}
