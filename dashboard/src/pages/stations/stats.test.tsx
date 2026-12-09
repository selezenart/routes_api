import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import LinePage from '../lines/LinePage'
import StationPage from './StationPage'
import StationsPage from './StationsPage'

const period = { start: '2026-11-21', end: '2026-11-27' }
const st = (eva: string, name: string, avg: number | null, extra = {}) => ({
  eva, name, stops: 100, cancelled: 2, on_time_share: avg == null ? null : 0.8, avg_delay_minutes: avg, ...extra,
})
const hour = (h: number, avg: number | null) => ({ hour: h, stops: 10, cancelled: 0, on_time_share: 0.75, avg_delay_minutes: avg })
const ln = (line: string, avg: number) => ({ line, stops: 50, cancelled: 1, on_time_share: 0.9, avg_delay_minutes: avg })
const summary = { stops: 321, cancelled: 4, on_time_share: 0.834, avg_delay_minutes: 3.46 }

function mockFetch(body: unknown, status = 200) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(
    async () => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }),
  )
}

function Where() {
  const l = useLocation()
  return <span data-testid="loc">{l.pathname + l.search}</span>
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/stations" element={<StationsPage />} />
        <Route path="/stations/:eva" element={<StationPage />} />
        <Route path="/lines/:line" element={<LinePage />} />
      </Routes>
      <Where />
    </MemoryRouter>,
  )
}

const stationsBody = {
  period,
  stations: [st('1', 'Alpha', 2), st('2', 'Zulu', 9.25), st('3', 'Mid', null, { stops: 5 })],
}
const names = () =>
  within(screen.getAllByRole('rowgroup')[1]).getAllByRole('row').map((r) => within(r).getAllByRole('cell')[0].textContent)

describe('StationsPage', () => {
  it('shows loading, then rows sorted worst delay first with formatting', async () => {
    mockFetch(stationsBody)
    renderAt('/stations')
    expect(screen.getByRole('status')).toHaveTextContent(/loading/i)
    await screen.findByRole('table')
    expect(names()).toEqual(['Zulu', 'Alpha', 'Mid'])
    expect(screen.getByText('9.3')).toBeInTheDocument()
    expect(screen.getAllByText('80%').length).toBe(2)
    expect(screen.getAllByText('–').length).toBe(2) // null share and null delay
    expect(screen.getByRole('columnheader', { name: 'Avg delay (min)' })).toHaveAttribute('aria-sort', 'descending')
    expect(screen.getByText(/under 6 minutes late/)).toBeInTheDocument()
  })

  it('sorts by column and toggles direction', async () => {
    mockFetch(stationsBody)
    renderAt('/stations')
    await screen.findByRole('table')
    fireEvent.click(screen.getByRole('button', { name: 'Station' }))
    expect(names()).toEqual(['Alpha', 'Mid', 'Zulu'])
    expect(screen.getByRole('columnheader', { name: 'Station' })).toHaveAttribute('aria-sort', 'ascending')
    fireEvent.click(screen.getByRole('button', { name: 'Station' }))
    expect(names()).toEqual(['Zulu', 'Mid', 'Alpha'])
    fireEvent.click(screen.getByRole('button', { name: 'Avg delay (min)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Avg delay (min)' }))
    expect(names()).toEqual(['Alpha', 'Zulu', 'Mid']) // null last
  })

  it('links station names', async () => {
    mockFetch(stationsBody)
    renderAt('/stations')
    expect(await screen.findByRole('link', { name: 'Zulu' })).toHaveAttribute('href', '/stations/2')
  })

  it('writes the period into the URL and refetches', async () => {
    const spy = mockFetch(stationsBody)
    renderAt('/stations')
    await screen.findByRole('table')
    fireEvent.click(screen.getByRole('button', { name: 'Last 14 days' }))
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toMatch(/^\/stations\?from=\d{4}-\d{2}-\d{2}&to=/))
    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2))
    expect(String(spy.mock.calls[1][0])).toMatch(/from=\d{4}-\d{2}-\d{2}&to=/)
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-10-01' } })
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toContain('from=2026-10-01'))
    fireEvent.click(screen.getByRole('button', { name: 'Last 7 days' }))
    await waitFor(() => expect(screen.getByTestId('loc').textContent).toBe('/stations'))
  })

  it('reads the period from the URL and carries it into links', async () => {
    const spy = mockFetch(stationsBody)
    renderAt('/stations?from=2026-11-01&to=2026-11-10')
    const link = await screen.findByRole('link', { name: 'Zulu' })
    expect(link).toHaveAttribute('href', '/stations/2?from=2026-11-01&to=2026-11-10')
    expect(String(spy.mock.calls[0][0])).toContain('from=2026-11-01')
    expect(screen.getByLabelText('To')).toHaveValue('2026-11-10')
  })

  it('shows an error with retry', async () => {
    const spy = mockFetch({ detail: 'range too long' }, 422)
    renderAt('/stations')
    expect(await screen.findByRole('alert')).toHaveTextContent('range too long')
    spy.mockImplementation(async () => new Response(JSON.stringify(stationsBody)))
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('table')).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    mockFetch({ period, stations: [] })
    renderAt('/stations')
    expect(await screen.findByText(/no stops recorded/i)).toBeInTheDocument()
  })
})

const stationBody = {
  period,
  station: st('8000105', 'Frankfurt(Main)Hbf', 3.46, { stops: 321, cancelled: 4, on_time_share: 0.834 }),
  by_hour: [hour(7, 4.2), hour(18, 8)],
  worst_lines: [ln('ICE 512', 12), ln('RE8', 4)],
}

describe('StationPage', () => {
  it('shows numbers, hour chart data and worst lines with encoded links', async () => {
    mockFetch(stationBody)
    renderAt('/stations/8000105')
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Frankfurt(Main)Hbf')
    expect(screen.getByText('321')).toBeInTheDocument()
    expect(screen.getByText('83%')).toBeInTheDocument()
    expect(screen.getByText('3.5')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'ICE 512' })).toHaveAttribute('href', '/lines/ICE%20512')
    const table = screen.getByRole('table', { name: /by hour of day/i })
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(within(table).getByText('4.2')).toBeInTheDocument()
    expect(screen.getByLabelText(/by hour of day, 2 hours/i)).toBeInTheDocument()
  })

  it('shows Unknown station on 404', async () => {
    mockFetch({ detail: 'Unknown station' }, 404)
    renderAt('/stations/999')
    expect(await screen.findByText('Unknown station')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to all stations' })).toHaveAttribute('href', '/stations')
  })

  it('shows other errors with retry', async () => {
    mockFetch({ detail: 'boom' }, 500)
    renderAt('/stations/1')
    expect(await screen.findByRole('alert')).toHaveTextContent('boom')
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('shows empty states', async () => {
    mockFetch({ ...stationBody, by_hour: [], worst_lines: [] })
    renderAt('/stations/1')
    await screen.findByRole('heading', { level: 2, name: 'Worst lines' })
    expect(screen.getByText(/no line has enough stops/i)).toBeInTheDocument()
    expect(screen.getByText(/no stops recorded/i)).toBeInTheDocument()
  })
})

describe('LinePage', () => {
  const lineBody = {
    period,
    line: 'ICE 512',
    summary,
    by_station: [st('2', 'Zulu', 9.25), st('1', 'Alpha', 2)],
    by_hour: [hour(6, 1)],
  }

  it('shows summary, stations worst first and hour chart', async () => {
    const spy = mockFetch(lineBody)
    renderAt('/lines/ICE%20512')
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Line ICE 512')
    expect(String(spy.mock.calls[0][0])).toContain('/lines/ICE%20512')
    expect(screen.getByText('321')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Zulu' })).toHaveAttribute('href', '/stations/2')
    expect(screen.getByRole('table', { name: /by hour of day/i })).toBeInTheDocument()
  })

  it('shows the no-data message on 404', async () => {
    mockFetch({ detail: 'nope' }, 404)
    renderAt('/lines/X')
    expect(await screen.findByText('No data for this line in this period')).toBeInTheDocument()
  })

  it('shows empty states', async () => {
    mockFetch({ ...lineBody, by_station: [], by_hour: [] })
    renderAt('/lines/X')
    await screen.findByRole('heading', { level: 2, name: /by station/i })
    expect(screen.getAllByText(/no stops recorded/i)).toHaveLength(2)
  })

  it('shows errors with retry', async () => {
    mockFetch({ detail: 'down' }, 503)
    renderAt('/lines/X')
    expect(await screen.findByRole('alert')).toHaveTextContent('down')
  })
})
