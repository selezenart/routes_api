import type { ConnectionOption } from '../../api/client'
import { duration, minutes, percent as pct, plural } from '../../lib/format'
import './connection.css'

interface Props {
  option: ConnectionOption
  index: number
}

/** One connection option: summary, then every leg with its history, then transfer risk. */
export default function ConnectionCard({ option, index }: Props) {
  const title = `Option ${index + 1}`
  return (
    <article className="connection-card" aria-label={title}>
      <header className="connection-head">
        <h3>{title}</h3>
        <p className="connection-times">
          {`${option.planned_departure} -> ${option.planned_arrival}`}
        </p>
      </header>
      <dl className="connection-summary">
        <div>
          <dt>Duration</dt>
          <dd>{duration(option.planned_duration_minutes)}</dd>
        </div>
        <div>
          <dt>Transfers</dt>
          <dd>{option.transfers === 0 ? 'Direct' : plural(option.transfers, 'transfer', 'transfers')}</dd>
        </div>
        <div>
          <dt>Expected delay at arrival</dt>
          <dd>{minutes(option.expected_arrival_delay_minutes)}</dd>
        </div>
        <div>
          <dt>On-time chance</dt>
          <dd className="connection-chance">{pct(option.on_time_share)}</dd>
        </div>
      </dl>
      <ol className="connection-legs">
        {option.legs.map((leg, i) => (
          <li key={`${leg.line}-${leg.departure}-${i}`}>
            <p className="leg-route">
              <strong>{leg.line}</strong> {`${leg.from_name} ${leg.departure} -> ${leg.to_name} ${leg.arrival}`}
            </p>
            <p className="leg-stats">
              {`${plural(leg.runs, 'run', 'runs')} observed`} · {`avg arrival delay ${minutes(leg.avg_arrival_delay_minutes)}`} ·{' '}
              {`${pct(leg.on_time_share)} on time`} · {`${pct(leg.cancelled_share)} cancelled`}
            </p>
            {i < option.transfer_minutes.length && (
              <p className="leg-transfer">
                {`${option.transfer_minutes[i]} min to change at ${leg.to_name}`}
                {option.missed_transfer_share != null && i === 0 && (
                  <span className="transfer-risk">
                    {` · ${pct(option.missed_transfer_share)} chance of missing it`}
                  </span>
                )}
              </p>
            )}
          </li>
        ))}
      </ol>
    </article>
  )
}

