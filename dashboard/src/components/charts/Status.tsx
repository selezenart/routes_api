import { ApiError } from '../../api/client'

export function Loading({ what }: { what: string }) {
  return (
    <p role="status" className="status">
      Loading {what}…
    </p>
  )
}

export function ErrorBox({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const text = error instanceof ApiError ? `${error.message} (HTTP ${error.status})` : error.message
  return (
    <div role="alert" className="status status-error">
      <p>Could not load data: {text}</p>
      <button type="button" onClick={onRetry}>
        Retry
      </button>
    </div>
  )
}
