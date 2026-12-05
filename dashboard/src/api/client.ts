// Typed access to the FastAPI backend. Types come from openapi.json (npm run gen:api).
import type { components } from './schema'

type Schemas = components['schemas']
export type StationList = Schemas['StationList']
export type StationDetail = Schemas['StationDetail']
export type StationStats = Schemas['StationStats']
export type LineList = Schemas['LineList']
export type LineDetail = Schemas['LineDetail']
export type LineStats = Schemas['LineStats']
export type HourStats = Schemas['HourStats']
export type ConnectionSearch = Schemas['ConnectionSearch']
export type ConnectionOption = Schemas['ConnectionOption']
export type ConnectionLeg = Schemas['ConnectionLeg']
export type DayType = ConnectionSearch['day_type']

/** History window as Berlin dates, YYYY-MM-DD, both inclusive. Omitted: the API's default. */
export interface Period {
  from?: string
  to?: string
}

export interface ConnectionQuery extends Period {
  from_eva: string
  to_eva: string
  depart_after: string // HH:MM
  day?: DayType
  via_eva?: string
  max_minutes?: number
}

export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')

if (import.meta.env.PROD && !import.meta.env.VITE_API_URL) {
  console.warn('VITE_API_URL is not set; the dashboard calls http://localhost:8000.')
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type Params = Record<string, string | number | undefined>

export async function getJson<T>(path: string, params: Params = {}, signal?: AbortSignal): Promise<T> {
  const url = new URL(API_URL + path)
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') url.searchParams.set(key, String(value))
  }
  const response = await fetch(url, { signal, headers: { accept: 'application/json' } })
  if (!response.ok) throw new ApiError(response.status, await errorMessage(response))
  return (await response.json()) as T
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
    if (Array.isArray(body.detail)) {
      return body.detail.map((d: { msg?: string }) => d.msg ?? '').filter(Boolean).join('; ')
    }
  } catch {
    // not JSON
  }
  return response.statusText || `HTTP ${response.status}`
}

export const api = {
  stations: (period: Period = {}, signal?: AbortSignal) =>
    getJson<StationList>('/stations', { ...period }, signal),
  station: (eva: string, period: Period = {}, signal?: AbortSignal) =>
    getJson<StationDetail>(`/stations/${encodeURIComponent(eva)}`, { ...period }, signal),
  lines: (period: Period = {}, signal?: AbortSignal) =>
    getJson<LineList>('/lines', { ...period }, signal),
  line: (line: string, period: Period = {}, signal?: AbortSignal) =>
    getJson<LineDetail>(`/lines/${encodeURIComponent(line)}`, { ...period }, signal),
  connections: (query: ConnectionQuery, signal?: AbortSignal) =>
    getJson<ConnectionSearch>('/connections', { ...query }, signal),
}
