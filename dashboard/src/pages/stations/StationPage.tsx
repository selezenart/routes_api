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

export default function StationPage() {
  const { eva = '' } = useParams()
  const [period, setPeriod] = usePeriod()
  const query = periodQuery(period)
  const { state, retry } = useApi((signal) => api.station(eva, period, signal), `${eva}${query}`)
  const notFound = state.status === 'error' && state.error instanceof ApiError && state.error.status === 404

  return (
    <section>
      <p>
        <Link to={`/stations${query}`}>All stations</Link>
      </p>
      {state.status === 'ready' ? <h1>{state.data.station.name}</h1> : <h1>Station</h1>}
      <PeriodPicker period={period} onChange={setPeriod} />
      {state.status === 'loading' && <Loading what="station" />}
      {notFound && (
        <div role="alert" className="status">
          <p>Unknown station</p>
          <Link to={`/stations${query}`}>Back to all stations</Link>
        </div>
      )}
      {state.status === 'error' && !notFound && <ErrorBox error={state.error} onRetry={retry} />}
      {state.status === 'ready' && (
        <>
          <Summary data={state.data.station} />
          <h2>Average delay by hour of day</h2>
          {state.data.by_hour.length === 0 ? (
            <p>No stops recorded in this period.</p>
          ) : (
            <DelayByHourChart hours={state.data.by_hour} />
          )}
          <h2>Worst lines</h2>
          {state.data.worst_lines.length === 0 ? (
            <p>No line has enough stops in this period to be ranked.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Line</th>
                    <th scope="col">Stops</th>
                    <th scope="col">On time</th>
                    <th scope="col">Avg delay (min)</th>
                  </tr>
                </thead>
                <tbody>
                  {state.data.worst_lines.map((l) => (
                    <tr key={l.line}>
                      <td>
                        <Link to={`/lines/${encodeURIComponent(l.line)}${query}`}>{l.line}</Link>
                      </td>
                      <td>{l.stops}</td>
                      <td>{percent(l.on_time_share)}</td>
                      <td>{minutes(l.avg_delay_minutes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="note">
            On time means under 6 minutes late. Only stops seen by the collector count. Lines
            need at least 3 stops in the period to be ranked.
          </p>
        </>
      )}
    </section>
  )
}
