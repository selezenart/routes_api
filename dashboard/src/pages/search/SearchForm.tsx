import { useState, type FormEvent } from 'react'
import { stationLabel } from '../../lib/stations'
import type { DayType } from '../../api/client'
import { DEFAULT_CHANGES, berlinNow, isMaxMinutes, isTime, todayDayType, type SearchQuery } from './queryParams'

export interface StationOption {
  eva: string
  name: string
}

interface Props {
  stations: StationOption[]
  initial: SearchQuery | null
  onSubmit: (query: SearchQuery) => void
}


/** Search form. Remounted (keyed) when the URL query changes, so it always mirrors the URL. */
export default function SearchForm({ stations, initial, onSubmit }: Props) {
  const [from, setFrom] = useState(initial?.from_eva ?? '')
  const [to, setTo] = useState(initial?.to_eva ?? '')
  const [via, setVia] = useState(initial?.via_eva ?? '')
  const [at, setAt] = useState(initial?.depart_after ?? berlinNow().time)
  const [day, setDay] = useState<DayType>(initial?.day ?? todayDayType())
  const [max, setMax] = useState(initial?.max_minutes?.toString() ?? '')
  const [changes, setChanges] = useState(String(initial?.max_transfers ?? DEFAULT_CHANGES))
  const [start, setStart] = useState(initial?.from ?? '')
  const [end, setEnd] = useState(initial?.to ?? '')
  const [submitted, setSubmitted] = useState(false)

  const errors: Record<string, string> = {}
  if (from && to && from === to) errors.to = 'Choose two different stations.'
  if (via && (via === from || via === to)) errors.via = 'Via must differ from From and To.'
  if (submitted) {
    if (!from) errors.from = 'Choose a start station.'
    if (!to) errors.to = 'Choose a destination.'
    if (!isTime(at)) errors.at = 'Enter a time as HH:MM.'
    if (max !== '' && !isMaxMinutes(max)) errors.max = 'Enter whole minutes from 1 to 1440.'
    if (start && end && start > end) errors.period = 'The history start must not be after its end.'
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    setSubmitted(true)
    const bad =
      !from || !to || from === to || !isTime(at) || (via !== '' && (via === from || via === to)) ||
      (max !== '' && !isMaxMinutes(max)) || (start !== '' && end !== '' && start > end)
    if (bad) return
    const q: SearchQuery = { from_eva: from, to_eva: to, depart_after: at, day }
    if (via) q.via_eva = via
    if (max) q.max_minutes = Number(max)
    if (Number(changes) !== DEFAULT_CHANGES) q.max_transfers = Number(changes)
    if (start) q.from = start
    if (end) q.to = end
    onSubmit(q)
  }

  const options = (placeholder: string) => (
    <>
      <option value="">{placeholder}</option>
      {stations.map((s) => (
        <option key={s.eva} value={s.eva}>
          {stationLabel(s.eva, s.name)}
        </option>
      ))}
    </>
  )
  const err = (key: string) =>
    errors[key] ? (
      <p className="field-error" role="alert" id={`err-${key}`}>
        {errors[key]}
      </p>
    ) : null
  const described = (key: string) => (errors[key] ? { 'aria-describedby': `err-${key}`, 'aria-invalid': true } : {})

  return (
    <form className="search-form" onSubmit={submit} noValidate>
      <div className="field">
        <label htmlFor="s-from">From</label>
        <select id="s-from" value={from} onChange={(e) => setFrom(e.target.value)} {...described('from')}>
          {options('Choose station')}
        </select>
        {err('from')}
      </div>
      <div className="field">
        <label htmlFor="s-to">To</label>
        <select id="s-to" value={to} onChange={(e) => setTo(e.target.value)} {...described('to')}>
          {options('Choose station')}
        </select>
        {err('to')}
      </div>
      <div className="actions">
        <button
          type="button"
          onClick={() => {
            setFrom(to)
            setTo(from)
          }}
        >
          Swap From and To
        </button>
      </div>
      <div className="field">
        <label htmlFor="s-at">Depart after</label>
        <input id="s-at" type="time" value={at} onChange={(e) => setAt(e.target.value)} {...described('at')} />
        {err('at')}
      </div>
      <div className="field">
        <label htmlFor="s-day">Day</label>
        <select id="s-day" value={day} onChange={(e) => setDay(e.target.value as DayType)}>
          <option value="weekday">Weekday</option>
          <option value="weekend">Weekend</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="s-via">Via station (optional)</label>
        <select id="s-via" value={via} onChange={(e) => setVia(e.target.value)} {...described('via')}>
          {options('Any')}
        </select>
        {err('via')}
      </div>
      <div className="field">
        <label htmlFor="s-max">Max travel time (minutes, optional)</label>
        <input id="s-max" type="number" inputMode="numeric" value={max} onChange={(e) => setMax(e.target.value)} {...described('max')} />
        {err('max')}
      </div>
      <div className="field">
        <label htmlFor="s-changes">Max. changes</label>
        <select id="s-changes" value={changes} onChange={(e) => setChanges(e.target.value)}>
          <option value="0">Direct only</option>
          <option value="1">Up to 1</option>
          <option value="2">Up to 2</option>
        </select>
      </div>
      <fieldset>
        <legend>History period (optional, default last 28 days)</legend>
        <div className="field">
          <label htmlFor="s-start">History from</label>
          <input id="s-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="s-end">History to</label>
          <input id="s-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} {...described('period')} />
        </div>
        {err('period')}
      </fieldset>
      <div className="actions">
        <button type="submit">Search</button>
      </div>
    </form>
  )
}
