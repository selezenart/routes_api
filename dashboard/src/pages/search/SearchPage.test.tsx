import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import type { ConnectionSearch } from '../../api/client'
import { listSearches } from '../../lib/savedSearches'
import SearchPage from './SearchPage'

const stations = {
  period: { start: '2026-11-01', end: '2026-11-28' },
  stations: [
    { eva: '8000207', name: 'Köln Hbf', stops: 1, cancelled: 0, on_time_share: 1, avg_delay_minutes: 1 },
    { eva: '8000105', name: 'Frankfurt Hbf', stops: 1, cancelled: 0, on_time_share: 1, avg_delay_minutes: 1 },
    { eva: '8000001', name: 'Aachen Hbf', stops: 1, cancelled: 0, on_time_share: 1, avg_delay_minutes: 1 },
  ],
}
const leg = {
  line: 'ICE 11', from_eva: '8000105', from_name: 'Frankfurt Hbf', to_eva: '8000207', to_name: 'Köln Hbf',
  departure: '08:00', arrival: '09:10', runs: 12, avg_arrival_delay_minutes: 3, on_time_share: 0.75, cancelled_share: 0,
}
const result = (over: Partial<ConnectionSearch> = {}): ConnectionSearch => ({
  period: { start: '2026-11-01', end: '2026-11-28' },
  from_eva: '8000105', from_name: 'Frankfurt Hbf', to_eva: '8000207', to_name: 'Köln Hbf',
  depart_after: '08:00', day_type: 'weekday', max_transfers: 1,
  options: [{
    legs: [leg], transfers: 0, transfer_minutes: [], planned_departure: '08:00', planned_arrival: '09:10',
    planned_duration_minutes: 70, missed_transfer_share: null, expected_arrival_delay_minutes: 2, on_time_share: 0.9,
  }],
  ...over,
})

function mockFetch(connections: () => Response | Promise<Response>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = new URL(String(input))
    if (url.pathname === '/stations') return Response.json(stations)
    if (url.pathname === '/connections') return connections()
    return new Response('nope', { status: 404 })
  })
}
const connectionCalls = (spy: ReturnType<typeof mockFetch>) =>
  spy.mock.calls.map((c) => new URL(String(c[0]))).filter((u) => u.pathname === '/connections')

function Loc() {
  const l = useLocation()
  return <span data-testid="loc">{l.pathname + l.search}</span>
}
function renderPage(url = '/') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <SearchPage />
      <Loc />
    </MemoryRouter>,
  )
}

describe('SearchPage', () => {
  it('has the heading and lists stations sorted by name', async () => {
    mockFetch(() => Response.json(result()))
    renderPage()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/connection/i)
    await screen.findAllByRole('option', { name: 'Aachen Hbf' })
    const names = screen.getAllByRole('option', { name: /Hbf/ }).slice(0, 3).map((o) => o.textContent)
    expect(names).toEqual(['Aachen Hbf', 'Frankfurt Hbf', 'Köln Hbf'])
  })

  it('validates required fields and same stations', async () => {
    const spy = mockFetch(() => Response.json(result()))
    const user = userEvent.setup()
    renderPage()
    await screen.findAllByRole('option', { name: 'Aachen Hbf' })
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(screen.getAllByRole('alert').length).toBeGreaterThan(0)
    await user.selectOptions(screen.getByLabelText('From'), '8000105')
    await user.selectOptions(screen.getByLabelText('To'), '8000105')
    expect(screen.getByText(/different stations/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(connectionCalls(spy)).toHaveLength(0)
  })

  it('validates max minutes and period', async () => {
    const spy = mockFetch(() => Response.json(result()))
    const user = userEvent.setup()
    renderPage()
    await screen.findAllByRole('option', { name: 'Aachen Hbf' })
    await user.selectOptions(screen.getByLabelText('From'), '8000105')
    await user.selectOptions(screen.getByLabelText('To'), '8000207')
    await user.type(screen.getByLabelText(/Max travel time/), '0')
    await user.type(screen.getByLabelText('History from'), '2026-11-10')
    await user.type(screen.getByLabelText('History to'), '2026-11-01')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(screen.getByText(/whole minutes from 1 to 1440/i)).toBeInTheDocument()
    expect(screen.getByText(/start must not be after/i)).toBeInTheDocument()
    expect(connectionCalls(spy)).toHaveLength(0)
  })

  it('submits to the URL and renders the result', async () => {
    const spy = mockFetch(() => Response.json(result()))
    const user = userEvent.setup()
    renderPage()
    await screen.findAllByRole('option', { name: 'Aachen Hbf' })
    await user.selectOptions(screen.getByLabelText('From'), '8000105')
    await user.selectOptions(screen.getByLabelText('To'), '8000207')
    await user.selectOptions(screen.getByLabelText('Day'), 'weekend')
    await user.clear(screen.getByLabelText('Depart after'))
    await user.type(screen.getByLabelText('Depart after'), '08:00')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await screen.findByText(/Each leg shows how many observed runs/)
    expect(screen.getByTestId('loc').textContent).toBe('/?from=8000105&to=8000207&at=08%3A00&day=weekend')
    const q = connectionCalls(spy)[0].searchParams
    expect(q.get('from_eva')).toBe('8000105')
    expect(q.get('day')).toBe('weekend')
    expect(screen.getByText(/08:00 -> 09:10/)).toBeInTheDocument()
  })

  it('runs a search from URL params and fills the form', async () => {
    const spy = mockFetch(() => Response.json(result()))
    renderPage('/?from=8000105&to=8000207&at=08%3A00&day=weekday&via=8000001&max=120&start=2026-11-01&end=2026-11-20')
    await screen.findByText(/Each leg shows how many observed runs/)
    const q = connectionCalls(spy)[0].searchParams
    expect(Object.fromEntries(q)).toEqual({
      from_eva: '8000105', to_eva: '8000207', depart_after: '08:00', day: 'weekday',
      via_eva: '8000001', max_minutes: '120', from: '2026-11-01', to: '2026-11-20',
    })
    expect(screen.getByLabelText('From')).toHaveValue('8000105')
    expect(screen.getByLabelText(/Max travel time/)).toHaveValue(120)
    expect(screen.getByLabelText('History to')).toHaveValue('2026-11-20')
  })

  it('swaps from and to', async () => {
    mockFetch(() => Response.json(result()))
    const user = userEvent.setup()
    renderPage()
    await screen.findAllByRole('option', { name: 'Aachen Hbf' })
    await user.selectOptions(screen.getByLabelText('From'), '8000105')
    await user.selectOptions(screen.getByLabelText('To'), '8000207')
    await user.click(screen.getByRole('button', { name: /swap/i }))
    expect(screen.getByLabelText('From')).toHaveValue('8000207')
    expect(screen.getByLabelText('To')).toHaveValue('8000105')
  })

  it('renders transfer options', async () => {
    mockFetch(() => Response.json(result({
      options: [{
        legs: [leg, { ...leg, line: 'RE 8', from_name: 'Köln Hbf', to_name: 'Aachen Hbf' }],
        transfers: 1, transfer_minutes: [9], planned_departure: '08:00', planned_arrival: '10:00',
        planned_duration_minutes: 120, missed_transfer_share: 0.1, expected_arrival_delay_minutes: 5, on_time_share: 0.6,
      }],
    })))
    renderPage('/?from=8000105&to=8000207&at=08%3A00')
    expect(await screen.findByText(/9 min to change/)).toBeInTheDocument()
    expect(screen.getByText(/10%/)).toBeInTheDocument()
    expect(screen.getByText('RE 8')).toBeInTheDocument()
  })

  it('shows the API message when there are no options', async () => {
    mockFetch(() => Response.json(result({ options: [], message: 'No direct or one-change trains found.' })))
    renderPage('/?from=8000105&to=8000207&at=08%3A00')
    expect(await screen.findByText('No direct or one-change trains found.')).toBeInTheDocument()
  })

  it('shows API errors and retries', async () => {
    let fail = true
    const spy = mockFetch(() =>
      fail ? Response.json({ detail: 'Unknown station' }, { status: 404 }) : Response.json(result()),
    )
    const user = userEvent.setup()
    renderPage('/?from=8000105&to=8000207&at=08%3A00')
    expect(await screen.findByRole('alert')).toHaveTextContent('Unknown station')
    fail = false
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await screen.findByText(/Each leg shows how many observed runs/)
    expect(connectionCalls(spy)).toHaveLength(2)
  })

  it('shows a loading state', async () => {
    mockFetch(() => new Promise<Response>(() => {}))
    renderPage('/?from=8000105&to=8000207&at=08%3A00')
    expect(await screen.findByText(/Searching/)).toBeInTheDocument()
  })

  it('saves the current search with the default name', async () => {
    mockFetch(() => Response.json(result()))
    const user = userEvent.setup()
    renderPage('/?from=8000105&to=8000207&at=08%3A00&day=weekday')
    await screen.findByText(/Each leg shows how many observed runs/)
    expect(screen.getByLabelText('Name')).toHaveValue('Frankfurt Hbf -> Köln Hbf, 08:00, weekday')
    await user.click(screen.getByRole('button', { name: 'Save search' }))
    await waitFor(() => expect(listSearches()).toHaveLength(1))
    expect(screen.getByRole('status')).toHaveTextContent(/saved/i)
  })

  it('still works and says so when storage throws', async () => {
    mockFetch(() => Response.json(result()))
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('denied')
    })
    const user = userEvent.setup()
    renderPage('/?from=8000105&to=8000207&at=08%3A00')
    await screen.findByText(/Each leg shows how many observed runs/)
    await user.click(screen.getByRole('button', { name: 'Save search' }))
    expect(screen.getByText(/could not save/i)).toBeInTheDocument()
    expect(screen.getByText(/08:00 -> 09:10/)).toBeInTheDocument()
  })

  it('sends max_transfers and keeps changes in the URL', async () => {
    const spy = mockFetch(() => Response.json(result()))
    const user = userEvent.setup()
    renderPage()
    await screen.findAllByRole('option', { name: 'Aachen Hbf' })
    await user.selectOptions(screen.getByLabelText('From'), '8000105')
    await user.selectOptions(screen.getByLabelText('To'), '8000207')
    expect(screen.getByLabelText('Max. changes')).toHaveValue('1')
    await user.selectOptions(screen.getByLabelText('Max. changes'), '2')
    await user.clear(screen.getByLabelText('Depart after'))
    await user.type(screen.getByLabelText('Depart after'), '08:00')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await screen.findByText(/Each leg shows how many observed runs/)
    expect(screen.getByTestId('loc').textContent).toContain('changes=2')
    expect(connectionCalls(spy)[0].searchParams.get('max_transfers')).toBe('2')
    expect(screen.getByLabelText('Max. changes')).toHaveValue('2')
  })

  it('does not send max_transfers by default', async () => {
    const spy = mockFetch(() => Response.json(result()))
    renderPage('/?from=8000105&to=8000207&at=08%3A00')
    await screen.findByText(/Each leg shows how many observed runs/)
    expect(connectionCalls(spy)[0].searchParams.has('max_transfers')).toBe(false)
  })

  it('shows direct only from changes=0', async () => {
    const spy = mockFetch(() => Response.json(result()))
    renderPage('/?from=8000105&to=8000207&at=08%3A00&changes=0')
    await screen.findByText(/Each leg shows how many observed runs/)
    expect(connectionCalls(spy)[0].searchParams.get('max_transfers')).toBe('0')
    expect(screen.getByLabelText('Max. changes')).toHaveValue('0')
  })

  it('rejects an invalid changes param', async () => {
    renderPage('/?from=8000105&to=8000207&at=08%3A00&changes=5')
    expect(await screen.findByText(/not valid/)).toBeInTheDocument()
  })

  it('Later and Earlier rerun with moved depart_after and keep other params', async () => {
    let n = 0
    const spy = mockFetch(() => {
      const r = result()
      // later searches only return departures at or after their depart_after
      if (n++ > 0) r.options[0].planned_departure = '08:05'
      return Response.json(r)
    })
    const user = userEvent.setup()
    renderPage('/?from=8000105&to=8000207&at=08%3A00&day=weekend&changes=2')
    await screen.findByText(/Each leg shows how many observed runs/)
    await user.click(screen.getByRole('button', { name: /later connections/i }))
    await waitFor(() => expect(connectionCalls(spy)).toHaveLength(2))
    const loc = screen.getByTestId('loc').textContent!
    expect(loc).toContain('at=08%3A01')
    expect(loc).toContain('day=weekend')
    expect(loc).toContain('changes=2')
    expect(connectionCalls(spy)[1].searchParams.get('depart_after')).toBe('08:01')
    await screen.findByText(/Each leg shows how many observed runs/)
    await user.click(screen.getByRole('button', { name: /earlier/i }))
    await waitFor(() => expect(connectionCalls(spy)).toHaveLength(3))
    expect(connectionCalls(spy)[2].searchParams.get('depart_after')).toBe('05:05')
  })

  it('steps forward through an empty window', async () => {
    const spy = mockFetch(() => Response.json(result({ options: [], message: 'none' })))
    const user = userEvent.setup()
    renderPage('/?from=8000105&to=8000207&at=08%3A00')
    await user.click(await screen.findByRole('button', { name: /later connections/i }))
    await waitFor(() => expect(connectionCalls(spy)).toHaveLength(2))
    expect(connectionCalls(spy)[1].searchParams.get('depart_after')).toBe('11:00')
  })
})
