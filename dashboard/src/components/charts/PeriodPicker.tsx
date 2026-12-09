import { useId } from 'react'
import type { Period } from '../../api/client'
import { berlinToday, shiftDate } from './period'
import './charts.css'

interface Props {
  period: Period
  onChange: (period: Period) => void
}

/** Presets plus custom from/to. The parent keeps the value in the URL. */
export default function PeriodPicker({ period, onChange }: Props) {
  const id = useId()
  const today = berlinToday()
  const last14 = { from: shiftDate(today, 13), to: today }
  const isDefault = !period.from && !period.to
  const is14 = period.from === last14.from && period.to === last14.to

  return (
    <fieldset className="period-picker">
      <legend>Period</legend>
      <button type="button" aria-pressed={isDefault} onClick={() => onChange({})}>
        Last 7 days
      </button>
      <button type="button" aria-pressed={is14} onClick={() => onChange(last14)}>
        Last 14 days
      </button>
      <label htmlFor={`${id}-from`}>From</label>
      <input
        id={`${id}-from`}
        type="date"
        value={period.from ?? ''}
        max={period.to}
        onChange={(e) => onChange({ ...period, from: e.target.value || undefined })}
      />
      <label htmlFor={`${id}-to`}>To</label>
      <input
        id={`${id}-to`}
        type="date"
        value={period.to ?? ''}
        min={period.from}
        onChange={(e) => onChange({ ...period, to: e.target.value || undefined })}
      />
    </fieldset>
  )
}
