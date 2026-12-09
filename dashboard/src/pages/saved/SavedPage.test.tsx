import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { listSearches, saveSearch, STORAGE_KEY } from '../../lib/savedSearches'
import SavedPage from './SavedPage'

const q = { from_eva: '1', to_eva: '2', depart_after: '08:00', day: 'weekend' as const, max_minutes: 90 }

function Loc() {
  const l = useLocation()
  return <span data-testid="loc">{l.pathname + l.search}</span>
}
function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/saved']}>
      <Routes>
        <Route path="/saved" element={<SavedPage />} />
        <Route path="*" element={<Loc />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('SavedPage', () => {
  it('shows an empty state linking to search', () => {
    renderPage()
    expect(screen.getByText(/nothing saved/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /search/i })).toHaveAttribute('href', '/')
  })

  it('lists, reruns, renames and deletes', async () => {
    saveSearch(q, 'Commute')
    const user = userEvent.setup()
    renderPage()
    expect(screen.getByText('Commute')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Rename Commute' }))
    const input = screen.getByLabelText('New name')
    await user.clear(input)
    await user.type(input, 'Work{Enter}')
    expect(screen.getByText('Work')).toBeInTheDocument()
    expect(listSearches()[0].name).toBe('Work')

    await user.click(screen.getByRole('button', { name: 'Delete Work' }))
    expect(screen.getByText(/nothing saved/i)).toBeInTheDocument()
    expect(listSearches()).toEqual([])
  })

  it('reruns by navigating to the search with params', async () => {
    saveSearch(q, 'Commute')
    const user = userEvent.setup()
    renderPage()
    await user.click(screen.getByRole('link', { name: 'Run Commute' }))
    expect(screen.getByTestId('loc').textContent).toBe('/?from=1&to=2&at=08%3A00&day=weekend&max=90')
  })

  it('copes with corrupt storage', () => {
    localStorage.setItem(STORAGE_KEY, '{oops')
    renderPage()
    expect(screen.getByText(/nothing saved/i)).toBeInTheDocument()
  })

  it('copes with throwing storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    renderPage()
    expect(screen.getByText(/nothing saved/i)).toBeInTheDocument()
  })
})

describe('SavedPage route line', () => {
  it('shows the stations even after the search was renamed, EVA numbers for old entries', () => {
    const q = { from_eva: '8000261', to_eva: '8000284', depart_after: '08:00', via_eva: '8000260' }
    saveSearch(q, 'Renamed', { from: 'München Hbf', to: 'Nürnberg Hbf', via: 'Würzburg Hbf' })
    saveSearch({ from_eva: '8000157', to_eva: '8000096', depart_after: '07:00' }, 'Old style')

    render(
      <MemoryRouter>
        <SavedPage />
      </MemoryRouter>,
    )

    expect(screen.getByText(/München Hbf → Nürnberg Hbf via Würzburg Hbf/)).toBeInTheDocument()
    expect(screen.getByText(/8000157 → 8000096/)).toBeInTheDocument()
  })
})

describe('SavedPage max changes', () => {
  it('keeps "up to 2 changes" when a saved search is run again', () => {
    saveSearch({ from_eva: '8000157', to_eva: '8000309', depart_after: '07:00', max_transfers: 2 } as never, 'Two changes')
    render(
      <MemoryRouter>
        <SavedPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('link', { name: 'Run Two changes' }).getAttribute('href')).toContain('changes=2')
  })
})
