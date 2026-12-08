import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../../api/client'

export type ApiState<T> =
  | { status: 'loading' }
  | { status: 'error'; error: ApiError | Error }
  | { status: 'ready'; data: T }

type Settled<T> = Exclude<ApiState<T>, { status: 'loading' }>

/** Loads data when `key` changes; `retry` reloads. Aborts the request on change or unmount.
 *
 * Each result remembers the request it answers; until the current request has a result the
 * state is "loading", so no state is set synchronously inside the effect.
 */
export function useApi<T>(load: (signal: AbortSignal) => Promise<T>, key: string) {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ request: string; state: Settled<T> } | null>(null)
  const loadRef = useRef(load)
  const request = `${key}#${attempt}`

  useEffect(() => {
    loadRef.current = load
  })

  useEffect(() => {
    const controller = new AbortController()
    loadRef.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setResult({ request, state: { status: 'ready', data } })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        const err = error instanceof Error ? error : new Error(String(error))
        setResult({ request, state: { status: 'error', error: err } })
      },
    )
    return () => controller.abort()
  }, [request])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  const state: ApiState<T> = result?.request === request ? result.state : { status: 'loading' }
  return { state, retry }
}
