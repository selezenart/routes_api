import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type StationStats } from '../../api/client'
import { minutesValue as minutes, percent } from '../../lib/format'
import PeriodPicker from '../../components/charts/PeriodPicker'
import { periodQuery, usePeriod } from '../../components/charts/period'
import { ErrorBox, Loading } from '../../components/charts/Status'
import { useApi } from '../../components/charts/useApi'
import '../../components/charts/charts.css'

type Key = 'name' | 'stops' | 'on_time_share' | 'avg_delay_minutes' | 'cancelled'
type Dir = 'asc' | 'desc'

const COLUMNS: { key: Key; label: string }[] = [
  { key: 'name', label: 'Station' },
  { key: 'stops', label: 'Stops' },
  { key: 'on_time_share', label: 'On time' },
  { key: 'avg_delay_minutes', label: 'Avg delay (min)' },
  { key: 'cancelled', label: 'Cancelled' },
]

function sortRows(rows: StationStats[], key: Key, dir: Dir): StationStats[] {
  const sign = dir === 'asc' ? 1 : -1
  return [...rows].sort((a, b) => {
    const x = a[key]
    const y = b[key]
    if (x == null && y == null) return 0
    if (x == null) return 1 // no data always last
    if (y == null) return -1
    const cmp = typeof x === 'string' ? x.localeCompare(String(y), 'de') : Number(x) - Number(y)
    return cmp * sign
  })
}

export default function StationsPage() {
  const [period, setPeriod] = usePeriod()
  const query = periodQuery(period)
  const { state, retry } = useApi((signal) => api.stations(period, signal), query)
  const [sort, setSort] = useState<{ key: Key; dir: Dir }>({ key: 'avg_delay_minutes', dir: 'desc' })

  const rows = useMemo(
    () => (state.status === 'ready' ? sortRows(state.data.stations, sort.key, sort.dir) : []),
    [state, sort],
  )

  const toggle = (key: Key) =>
    setSort((s) => (s.key === key ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: key === 'name' ? 'asc' : 'desc' }))

  return (
    <section>
      <h1>Stations</h1>
      <PeriodPicker period={period} onChange={setPeriod} />
      {state.status === 'loading' && <Loading what="stations" />}
      {state.status === 'error' && <ErrorBox error={state.error} onRetry={retry} />}
      {state.status === 'ready' && rows.length === 0 && <p>No stops recorded in this period.</p>}
      {state.status === 'ready' && rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <caption className="visually-hidden">Delay statistics per station</caption>
            <thead>
              <tr>
                {COLUMNS.map((c) => (
                  <th
                    key={c.key}
                    scope="col"
                    aria-sort={sort.key === c.key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}
                  >
                    <button type="button" onClick={() => toggle(c.key)}>
                      {c.label}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.eva}>
                  <td>
                    <Link to={`/stations/${encodeURIComponent(s.eva)}${query}`}>{s.name}</Link>
                  </td>
                  <td>{s.stops}</td>
                  <td>{percent(s.on_time_share)}</td>
                  <td>{minutes(s.avg_delay_minutes)}</td>
                  <td>{s.cancelled}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="note">
        On time means under 6 minutes late. Only stops seen by the collector count.
      </p>
    </section>
  )
}
