import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, type ConnectionSearch } from '../../api/client'
import ConnectionResults from '../../components/connection/ConnectionResults'
import SaveSearch from './SaveSearch'
import SearchForm, { type StationOption } from './SearchForm'
import { fromParams, toParams, type SearchQuery } from './queryParams'
import './search.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'done'; data: T }
type Settled<T> = Exclude<Load<T>, { status: 'loading' }>

const messageOf = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : 'Something went wrong.')

export default function SearchPage() {
  const [params, setParams] = useSearchParams()
  const key = params.toString()
  const query = fromParams(params)
  const [stations, setStations] = useState<Load<StationOption[]>>({ status: 'loading' })
  const [settled, setSettled] = useState<{ request: string; load: Settled<ConnectionSearch> } | null>(null)
  const [stationTry, setStationTry] = useState(0)
  const [searchTry, setSearchTry] = useState(0)

  useEffect(() => {
    const ctl = new AbortController()
    api
      .stations({}, ctl.signal)
      .then((r) => {
        const list = r.stations.map((s) => ({ eva: s.eva, name: s.name }))
        list.sort((a, b) => a.name.localeCompare(b.name, 'de'))
        setStations({ status: 'done', data: list })
      })
      .catch((e) => {
        if (!ctl.signal.aborted) setStations({ status: 'error', message: messageOf(e) })
      })
    return () => ctl.abort()
  }, [stationTry])

  // Each result remembers the request it answers; "loading" = no result for the current one yet.
  const request = `${key}#${searchTry}`
  const result: Load<ConnectionSearch> =
    settled?.request === request ? settled.load : { status: 'loading' }

  useEffect(() => {
    const q = fromParams(new URLSearchParams(key))
    if (!q) return
    const ctl = new AbortController()
    api
      .connections(q, ctl.signal)
      .then((data) => {
        if (!ctl.signal.aborted) setSettled({ request, load: { status: 'done', data } })
      })
      .catch((e) => {
        if (!ctl.signal.aborted) setSettled({ request, load: { status: 'error', message: messageOf(e) } })
      })
    return () => ctl.abort()
  }, [key, request])

  function submit(q: SearchQuery) {
    const next = toParams(q)
    if (next.toString() === key) setSearchTry((n) => n + 1)
    else setParams(next)
  }

  function moveTo(time: string) {
    if (query) setParams(toParams({ ...query, depart_after: time }))
  }

  return (
    <div className="search-page">
      <h1>Find a reliable connection</h1>
      <p>Pick two stations and a time. Options are ranked by expected arrival, using past delays.</p>

      {stations.status === 'loading' && <p>Loading stations...</p>}
      {stations.status === 'error' && (
        <div role="alert" className="search-error">
          <p>{`Could not load stations: ${stations.message}`}</p>
          <button type="button" onClick={() => { setStations({ status: 'loading' }); setStationTry((n) => n + 1) }}>
            Retry
          </button>
        </div>
      )}
      {stations.status === 'done' && (
        <SearchForm key={key} stations={stations.data} initial={query} onSubmit={submit} />
      )}

      <section aria-live="polite" aria-label="Results">
        {!query && key !== '' && (
          <p role="alert" className="search-error">
            These search parameters are not valid. Pick the stations and time again.
          </p>
        )}
        {query && result.status === 'loading' && <p>Searching...</p>}
        {query && result.status === 'error' && (
          <div role="alert" className="search-error">
            <p>{result.message}</p>
            <button type="button" onClick={() => setSearchTry((n) => n + 1)}>
              Retry
            </button>
          </div>
        )}
        {query && result.status === 'done' && (
          <>
            <ConnectionResults data={result.data} departAfter={query.depart_after} onDepartAfter={moveTo} />
            <SaveSearch
              key={key}
              query={query}
              fromName={result.data.from_name}
              toName={result.data.to_name}
              viaName={
                stations.status === 'done'
                  ? stations.data.find((s) => s.eva === query.via_eva)?.name
                  : undefined
              }
            />
          </>
        )}
      </section>
    </div>
  )
}
