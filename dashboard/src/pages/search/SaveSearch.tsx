import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { ConnectionQuery } from '../../api/client'
import { defaultName, saveSearch } from '../../lib/savedSearches'

interface Props {
  query: ConnectionQuery
  fromName: string
  toName: string
  viaName?: string
}

/** Name field + save button. Keyed by the query so the default name follows the search. */
export default function SaveSearch({ query, fromName, toName, viaName }: Props) {
  const [name, setName] = useState(defaultName(fromName, toName, query))
  const [result, setResult] = useState<'saved' | 'failed' | null>(null)

  return (
    <div>
      <div className="search-save">
        <div className="field">
          <label htmlFor="save-name">Name</label>
          <input id="save-name" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <button type="button" onClick={() => setResult(saveSearch(query, name, { from: fromName, to: toName, ...(viaName ? { via: viaName } : {}) }) ? 'saved' : 'failed')}>
          Save search
        </button>
      </div>
      <p role="status" className={result === 'failed' ? 'search-error' : undefined}>
        {result === 'saved' && (
          <>
            Search saved. <Link to="/saved">See saved searches</Link>
          </>
        )}
        {result === 'failed' && 'Could not save: browser storage is unavailable.'}
      </p>
    </div>
  )
}
