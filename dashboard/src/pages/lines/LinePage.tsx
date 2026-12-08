import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../../api/client'
import DelayByHourChart from '../../components/charts/DelayByHourChart'
import { minutesValue as minutes, percent } from '../../lib/format'
import PeriodPicker from '../../components/charts/PeriodPicker'
import { periodQuery, usePeriod } from '../../components/charts/period'
import { ErrorBox, Loading } from '../../components/charts/Status'
import Summary from '../../components/charts/Summary'
import { useApi } from '../../components/charts/useApi'
import '../../components/charts/charts.css'

export default function LinePage() {
  const { line = '' } = useParams()
  const [period, setPeriod] = usePeriod()
  const query = periodQuery(period)
  const { state, retry } = useApi((signal) => api.line(line, period, signal), `${line}${query}`)
  const notFound = state.status === 'error' && state.error instanceof ApiError && state.error.status === 404

  return (
    <section>
      <p>
        <Link to={`/stations${query}`}>All stations</Link>
      </p>
      <h1>Line {line}</h1>
      <PeriodPicker period={period} onChange={setPeriod} />
      {state.status === 'loading' && <Loading what="line" />}
      {notFound && (
        <div role="alert" className="status">
          <p>No data for this line in this period</p>
          <Link to={`/stations${query}`}>Back to all stations</Link>
        </div>
      )}
      {state.status === 'error' && !notFound && <ErrorBox error={state.error} onRetry={retry} />}
      {state.status === 'ready' && (
        <>
          <Summary data={state.data.summary} />
          <h2>Average delay by station</h2>
          {state.data.by_station.length === 0 ? (
            <p>No stops recorded in this period.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Station</th>
                    <th scope="col">Stops</th>
                    <th scope="col">On time</th>
                    <th scope="col">Avg delay (min)</th>
                  </tr>
                </thead>
                <tbody>
                  {state.data.by_station.map((s) => (
                    <tr key={s.eva}>
                      <td>
                        <Link to={`/stations/${encodeURIComponent(s.eva)}${query}`}>{s.name}</Link>
                      </td>
                      <td>{s.stops}</td>
                      <td>{percent(s.on_time_share)}</td>
                      <td>{minutes(s.avg_delay_minutes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <h2>Average delay by hour of day</h2>
          {state.data.by_hour.length === 0 ? (
            <p>No stops recorded in this period.</p>
          ) : (
            <DelayByHourChart hours={state.data.by_hour} />
          )}
          <p className="note">
            On time means under 6 minutes late. Only stops seen by the collector count.
          </p>
        </>
      )}
    </section>
  )
}
