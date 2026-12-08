import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { deleteSearch, listSearches, renameSearch, type SavedSearch } from '../../lib/savedSearches'
import { toParams } from '../search/queryParams'
import './saved.css'

function route(s: SavedSearch): string {
  const q = s.query
  const line = `${s.names?.from ?? q.from_eva} → ${s.names?.to ?? q.to_eva}`
  return q.via_eva ? `${line} via ${s.names?.via ?? q.via_eva}` : line
}

function describe(s: SavedSearch): string {
  const q = s.query
  const parts = [q.depart_after, q.day ?? 'weekday']
  if (q.max_minutes) parts.push(`max ${q.max_minutes} min`)
  return parts.join(', ')
}

export default function SavedPage() {
  const [items, setItems] = useState(listSearches)
  const [editing, setEditing] = useState<string | null>(null)
  const [draft, setDraft] = useState('')

  const refresh = () => setItems(listSearches())

  // Another tab saved or deleted a search: show the current list.
  useEffect(() => {
    const onStorage = () => setItems(listSearches())
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  function rename(e: FormEvent, id: string) {
    e.preventDefault()
    renameSearch(id, draft)
    setEditing(null)
    refresh()
  }

  return (
    <div className="saved-page">
      <h1>Saved searches</h1>
      {items.length === 0 ? (
        <p>
          Nothing saved yet. <Link to="/">Start a search</Link> and save it to run it again later.
        </p>
      ) : (
        <ul className="saved-list">
          {items.map((s) => (
            <li key={s.id}>
              <div className="saved-info">
                {editing === s.id ? (
                  <form onSubmit={(e) => rename(e, s.id)} onKeyDown={(e) => e.key === 'Escape' && setEditing(null)}>
                    <label htmlFor={`rename-${s.id}`}>New name</label>{' '}
                    <input id={`rename-${s.id}`} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />{' '}
                    <button type="submit">Save name</button>
                  </form>
                ) : (
                  <p>
                    <strong>{s.name}</strong>
                  </p>
                )}
                <p className="saved-route">{route(s)}</p>
                <p className="saved-meta">{describe(s)}</p>
              </div>
              <div className="saved-actions">
                <Link to={{ pathname: '/', search: toParams(s.query).toString() }} aria-label={`Run ${s.name}`}>
                  Run
                </Link>
                <button
                  type="button"
                  aria-label={`Rename ${s.name}`}
                  onClick={() => {
                    setEditing(s.id)
                    setDraft(s.name)
                  }}
                >
                  Rename
                </button>
                <button
                  type="button"
                  aria-label={`Delete ${s.name}`}
                  onClick={() => {
                    deleteSearch(s.id)
                    refresh()
                  }}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
