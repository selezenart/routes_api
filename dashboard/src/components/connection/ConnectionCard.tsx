import type { ConnectionOption } from '../../api/client'
import { duration, minutes, percent as pct, plural } from '../../lib/format'
import './connection.css'

interface Props {
  option: ConnectionOption
  index: number
}

/** One connection option: summary, then every leg with its history, then transfer risk. */
export const FEW_RUNS = 5

/** "9 of 12 runs on time": the count behind the percentage. */
function onTimeCount(share: number | null, runs: number): string {
  return share == null ? `no on-time data (${plural(runs, 'run', 'runs')})` : `${Math.round(share * runs)} of ${runs} runs on time`
}

export default function ConnectionCard({ option, index }: Props) {
  const title = `Option ${index + 1}`
  const fewest = option.legs.length ? Math.min(...option.legs.map((l) => l.runs)) : 0
  const few = option.legs.some((l) => l.runs < FEW_RUNS)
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
          <dt>Changes</dt>
          <dd>{option.transfers === 0 ? 'Direct' : plural(option.transfers, 'change', 'changes')}</dd>
        </div>
        <div>
          <dt>Expected delay at arrival</dt>
          <dd>{minutes(option.expected_arrival_delay_minutes)}</dd>
        </div>
        <div>
          <dt>On-time chance</dt>
          <dd className="connection-chance">
            {pct(option.on_time_share)}
            {option.transfers > 0 && (
              <span className="connection-basis-note">{` based on ${plural(fewest, 'run', 'runs')} (fewest of any leg)`}</span>
            )}
          </dd>
        </div>
        {option.missed_transfer_share != null && (
          <div>
            <dt>Chance of missing a change</dt>
            <dd className="transfer-risk">{pct(option.missed_transfer_share)}</dd>
          </div>
        )}
      </dl>
      {few && (
        <p className="few-observations" role="note">
          Few observations: at least one leg is based on fewer than {FEW_RUNS} runs, so treat these numbers as rough.
        </p>
      )}
      <ol className="connection-legs">
        {option.legs.map((leg, i) => (
          <li key={`${leg.line}-${leg.departure}-${i}`}>
            <p className="leg-route">
              <strong>{leg.line}</strong> {`${leg.from_name} ${leg.departure} -> ${leg.to_name} ${leg.arrival}`}
            </p>
            <p className="leg-stats">
              {onTimeCount(leg.on_time_share, leg.runs)} ({pct(leg.on_time_share)}) · {`avg arrival delay ${minutes(leg.avg_arrival_delay_minutes)}`} ·{' '}
              {`${pct(leg.cancelled_share)} cancelled`}
              {leg.runs < FEW_RUNS && <span className="few-badge">{' Few observations'}</span>}
            </p>
            {i < option.transfer_minutes.length && (
              <p className="leg-transfer">
                {`${option.transfer_minutes[i]} min to change at ${leg.to_name}`}
              </p>
            )}
          </li>
        ))}
      </ol>
    </article>
  )
}

