import type { ConnectionSearch } from '../../api/client'
import { isTime, stepTimes } from '../../pages/search/queryParams'
import { isAbroad } from '../../lib/stations'
import ConnectionCard from './ConnectionCard'

interface Props {
  data: ConnectionSearch
  /** The depart_after of the search that produced `data` (HH:MM). */
  departAfter?: string
  /** Rerun the search at another depart_after. Without it no stepping buttons show. */
  onDepartAfter?: (time: string) => void
}

const DB_NAVIGATOR = 'https://www.bahn.de/service/mobile/db-navigator'

/** Always shown with results: these are predictions from history, not live journey information. */
function Disclaimer() {
  return (
    <p role="note" className="connection-disclaimer">
      These are predictions from past delays, not a guarantee. For live information on your trip,
      such as cancellations, platform changes or replacement buses (Schienenersatzverkehr), use{' '}
      <a href={DB_NAVIGATOR}>DB Navigator</a> or bahn.de.
    </p>
  )
}

/** Stations abroad only have the trains DB reports, so say so when the search touches one. */
function AbroadNote({ data }: { data: ConnectionSearch }) {
  const names = [
    isAbroad(data.from_eva) ? data.from_name : null,
    isAbroad(data.to_eva) ? data.to_name : null,
  ].filter((n): n is string => n !== null)
  if (names.length === 0) return null
  return (
    <p className="connection-abroad">
      {names.join(' and ')} {names.length === 1 ? 'is' : 'are'} outside Germany. Only trains in
      Deutsche Bahn's data are included there, mostly cross-border long-distance trains; local
      trains abroad are missing.
    </p>
  )
}

/** Up to 3 option cards, the basis line, or the API's message when there are none; then Earlier / Later. */
export default function ConnectionResults({ data, departAfter, onDepartAfter }: Props) {
  const shown = data.options.slice(0, 3)
  const times = shown.map((o) => o.planned_departure).filter(isTime)
  const base = departAfter ?? data.depart_after

  let steps = null
  if (onDepartAfter && isTime(base)) {
    const { earlier, later } = stepTimes(base, times)
    steps = (
      <div className="connection-steps">
        {times.length > 0 && (
          <span>
            <button
              type="button"
              disabled={earlier === null}
              title={earlier === null ? 'No earlier trains today' : undefined}
              aria-describedby={earlier === null ? 'step-earlier-note' : undefined}
              onClick={() => earlier && onDepartAfter(earlier)}
            >
              Earlier connections
            </button>
            {earlier === null && <small id="step-earlier-note"> No earlier trains today.</small>}
          </span>
        )}
        <span>
          <button
            type="button"
            disabled={later === null}
            title={later === null ? 'No later trains today' : undefined}
            aria-describedby={later === null ? 'step-later-note' : undefined}
            onClick={() => later && onDepartAfter(later)}
          >
            Later connections
          </button>
          {later === null && <small id="step-later-note"> No later trains today.</small>}
        </span>
      </div>
    )
  }

  if (shown.length === 0) {
    return (
      <div className="connection-results">
        <p className="connection-empty">{data.message ?? 'No connections found.'}</p>
        <AbroadNote data={data} />
        <Disclaimer />
        {steps}
      </div>
    )
  }
  return (
    <div className="connection-results">
      <p className="connection-basis">
        {`History ${data.period.start} to ${data.period.end}. Each leg shows how many observed runs it is based on.`}
      </p>
      <AbroadNote data={data} />
      <Disclaimer />
      {shown.map((o, i) => (
        <ConnectionCard key={i} option={o} index={i} />
      ))}
      {steps}
    </div>
  )
}
