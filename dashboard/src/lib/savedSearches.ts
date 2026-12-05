// Saved searches live in localStorage (no accounts). Every storage access is guarded:
// private mode or a full disk must never break the page.
import type { ConnectionQuery } from '../api/client'

export const STORAGE_KEY = 'bahn-tracker:saved-searches:v1'

/** Station names at save time, so the list shows the route even after a rename. */
export interface RouteNames {
  from: string
  to: string
  via?: string
}

export interface SavedSearch {
  id: string
  name: string
  query: ConnectionQuery
  savedAt: string
  names?: RouteNames // missing in entries saved before names were stored
}

function isSaved(value: unknown): value is SavedSearch {
  if (typeof value !== 'object' || value === null) return false
  const v = value as Record<string, unknown>
  const q = v.query as Record<string, unknown> | null | undefined
  return (
    typeof v.id === 'string' &&
    typeof v.name === 'string' &&
    typeof q === 'object' &&
    q !== null &&
    typeof q.from_eva === 'string' &&
    typeof q.to_eva === 'string' &&
    typeof q.depart_after === 'string'
  )
}

export function listSearches(): SavedSearch[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const data: unknown = JSON.parse(raw)
    return Array.isArray(data) ? data.filter(isSaved) : []
  } catch {
    return []
  }
}

function write(items: SavedSearch[]): boolean {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items))
    return true
  } catch {
    return false
  }
}

export function defaultName(fromName: string, toName: string, query: ConnectionQuery): string {
  return `${fromName} -> ${toName}, ${query.depart_after}, ${query.day ?? 'weekday'}`
}

/** Returns the saved entry, or null if storage is unavailable. Newest first. */
export function saveSearch(query: ConnectionQuery, name: string, names?: RouteNames): SavedSearch | null {
  const id =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`
  const entry: SavedSearch = { id, name: name.trim() || 'Saved search', query, savedAt: new Date().toISOString() }
  if (names) entry.names = names
  return write([entry, ...listSearches()]) ? entry : null
}

export function renameSearch(id: string, name: string): void {
  const trimmed = name.trim()
  if (!trimmed) return
  write(listSearches().map((s) => (s.id === id ? { ...s, name: trimmed } : s)))
}

export function deleteSearch(id: string): void {
  write(listSearches().filter((s) => s.id !== id))
}
