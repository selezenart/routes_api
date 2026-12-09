import { useEffect, useState } from 'react'
import { getJson } from '../../api/client'
import type { components } from '../../api/schema'
import './status.css'

type Status = components['schemas']['CollectionStatus']

/** "just now", "5 min ago", "3 h ago" (hours from 120 min). */
function ago(minutes: number): string {
  if (minutes < 1) return 'just now'
  if (minutes >= 120) return `${Math.floor(minutes / 60)} h ago`
  return `${minutes} min ago`
}

/** Footer line: when data was last collected. Renders nothing if /status cannot be fetched. */
export default function CollectionStatus() {
  const [status, setStatus] = useState<Status | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    getJson<Status>('/status', {}, controller.signal)
      .then(setStatus)
      .catch(() => {}) // fail quietly
    return () => controller.abort()
  }, [])

  if (!status) return null
  let text: string
  if (status.minutes_since == null) text = 'No data collected yet'
  else if (status.stale) text = `Collection paused · data updated ${ago(status.minutes_since)}`
  else text = `Data updated ${ago(status.minutes_since)}`
  return (
    <p role="status" className={status.stale ? 'collection-status stale' : 'collection-status'}>
      {text}
    </p>
  )
}
