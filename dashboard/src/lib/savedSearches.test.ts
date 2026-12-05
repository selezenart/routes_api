import { describe, expect, it, vi } from 'vitest'
import { defaultName, deleteSearch, listSearches, renameSearch, saveSearch, STORAGE_KEY } from './savedSearches'

const query = { from_eva: '8000105', to_eva: '8000207', depart_after: '08:00', day: 'weekday' as const }

describe('savedSearches', () => {
  it('starts empty', () => {
    expect(listSearches()).toEqual([])
  })

  it('saves, lists newest first, renames and deletes', () => {
    const a = saveSearch(query, 'First')
    const b = saveSearch({ ...query, depart_after: '09:00' }, 'Second')
    expect(listSearches().map((s) => s.name)).toEqual(['Second', 'First'])
    renameSearch(a!.id, 'Renamed')
    expect(listSearches().find((s) => s.id === a!.id)?.name).toBe('Renamed')
    renameSearch(a!.id, '   ')
    expect(listSearches().find((s) => s.id === a!.id)?.name).toBe('Renamed')
    deleteSearch(b!.id)
    expect(listSearches()).toHaveLength(1)
    expect(listSearches()[0].query).toEqual(query)
  })

  it('uses one versioned key', () => {
    saveSearch(query, 'x')
    expect(STORAGE_KEY).toMatch(/v1$/)
    expect(localStorage.getItem(STORAGE_KEY)).toContain('"x"')
  })

  it('builds the default name', () => {
    expect(defaultName('Frankfurt', 'Köln', query)).toBe('Frankfurt -> Köln, 08:00, weekday')
  })

  it.each(['{not json', '{"a":1}', '[1,"x",{"id":"1"}]', 'null'])('tolerates corrupt data %s', (raw) => {
    localStorage.setItem(STORAGE_KEY, raw)
    expect(listSearches()).toEqual([])
    expect(saveSearch(query, 'ok')).not.toBeNull()
    expect(listSearches()).toHaveLength(1)
  })

  it('keeps valid entries next to invalid ones', () => {
    saveSearch(query, 'good')
    const list = JSON.parse(localStorage.getItem(STORAGE_KEY)!)
    localStorage.setItem(STORAGE_KEY, JSON.stringify([...list, { id: 5 }]))
    expect(listSearches().map((s) => s.name)).toEqual(['good'])
  })

  it('survives storage that throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('denied')
    })
    expect(listSearches()).toEqual([])
    expect(saveSearch(query, 'x')).toBeNull()
    expect(() => deleteSearch('1')).not.toThrow()
    expect(() => renameSearch('1', 'n')).not.toThrow()
  })
})

describe('station names', () => {
  it('stores route names with the search and keeps old entries without names readable', () => {
    const q = { from_eva: '8000261', to_eva: '8000284', depart_after: '08:00', via_eva: '8000260' }
    saveSearch(q, 'Morning', { from: 'München Hbf', to: 'Nürnberg Hbf', via: 'Würzburg Hbf' })
    const legacy = [{ id: 'old', name: 'Old', query: q, savedAt: '2026-11-01T00:00:00Z' }]
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]')
    localStorage.setItem(STORAGE_KEY, JSON.stringify([...stored, ...legacy]))

    const [saved, old] = listSearches()

    expect(saved.names).toEqual({ from: 'München Hbf', to: 'Nürnberg Hbf', via: 'Würzburg Hbf' })
    expect(old.names).toBeUndefined()
  })
})
