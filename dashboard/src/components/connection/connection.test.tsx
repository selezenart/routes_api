import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { ConnectionLeg, ConnectionOption } from '../../api/client'
import ConnectionCard from './ConnectionCard'
import ConnectionResults from './ConnectionResults'
import type { ConnectionSearch } from '../../api/client'

const leg = (over: Partial<ConnectionLeg> = {}): ConnectionLeg => ({
  line: 'ICE 11', from_eva: '1', from_name: 'Frankfurt', to_eva: '2', to_name: 'Köln',
  departure: '08:00', arrival: '09:10', runs: 12, avg_arrival_delay_minutes: 3.4,
  on_time_share: 0.75, cancelled_share: 0.05, ...over,
})
const option = (over: Partial<ConnectionOption> = {}): ConnectionOption => ({
  legs: [leg()], transfers: 0, transfer_minutes: [], planned_departure: '08:00',
  planned_arrival: '09:10', planned_duration_minutes: 70, missed_transfer_share: null,
  expected_arrival_delay_minutes: 4.2, on_time_share: 0.8, ...over,
})

describe('ConnectionCard', () => {
  it('renders a direct train', () => {
    render(<ConnectionCard option={option()} index={0} />)
    expect(screen.getByText(/08:00 -> 09:10/)).toBeInTheDocument()
    expect(screen.getByText(/1 h 10 min/)).toBeInTheDocument()
    expect(screen.getByText(/Direct/)).toBeInTheDocument()
    expect(screen.getByText(/80%/)).toBeInTheDocument()
    expect(screen.getByText('ICE 11')).toBeInTheDocument()
    expect(screen.getByText(/9 of 12 runs on time/)).toBeInTheDocument()
    expect(screen.getByText(/75%/)).toBeInTheDocument()
    expect(screen.queryByText(/few observations/i)).toBeNull()
    expect(screen.queryByText(/missed/i)).toBeNull()
  })

  it('renders a transfer with slack and risk, and tolerates nulls', () => {
    const o = option({
      transfers: 1, transfer_minutes: [7], missed_transfer_share: 0.125, on_time_share: null,
      legs: [leg(), leg({ line: 'RE 8', from_name: 'Köln', to_name: 'Aachen', avg_arrival_delay_minutes: null, on_time_share: null })],
    })
    render(<ConnectionCard option={o} index={1} />)
    expect(screen.getByText(/1 change/)).toBeInTheDocument()
    expect(screen.getByText(/7 min to change/)).toBeInTheDocument()
    expect(screen.getByText(/13%/)).toBeInTheDocument()
    expect(screen.getAllByText(/–/).length).toBeGreaterThan(0)
  })
})

describe('honest reliability', () => {
  it('shows counts and the few-observations note', () => {
    const o = option({
      transfers: 1, transfer_minutes: [7], missed_transfer_share: 0.2, on_time_share: 0,
      legs: [leg({ runs: 12 }), leg({ runs: 3, on_time_share: 0, line: 'RE 8' })],
    })
    render(<ConnectionCard option={o} index={0} />)
    expect(screen.getByText(/0 of 3 runs on time/)).toBeInTheDocument()
    expect(screen.getByText(/based on 3 runs \(fewest of any leg\)/)).toBeInTheDocument()
    expect(screen.getAllByText(/few observations/i).length).toBeGreaterThan(0)
    expect(screen.getByText(/Chance of missing a change/)).toBeInTheDocument()
  })

  it('renders two changes with three legs and two change rows', () => {
    const o = option({
      transfers: 2, transfer_minutes: [6, 11], missed_transfer_share: 0.3,
      legs: [leg({ to_name: 'A' }), leg({ line: 'RE 1', from_name: 'A', to_name: 'B' }), leg({ line: 'S 1', from_name: 'B', to_name: 'Z' })],
    })
    render(<ConnectionCard option={o} index={0} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(3)
    expect(screen.getByText(/6 min to change at A/)).toBeInTheDocument()
    expect(screen.getByText(/11 min to change at B/)).toBeInTheDocument()
    expect(screen.getByText(/2 changes/)).toBeInTheDocument()
    expect(screen.getAllByText(/Chance of missing a change/)).toHaveLength(1)
  })
})

const search = (options: ConnectionOption[], over: Partial<ConnectionSearch> = {}): ConnectionSearch => ({
  period: { start: '2026-11-01', end: '2026-11-28' }, from_eva: '1', from_name: 'F', to_eva: '2', to_name: 'T',
  depart_after: '08:00', day_type: 'weekday', options, ...over,
}) as ConnectionSearch

describe('ConnectionResults stepping', () => {
  const opts = [
    option({ planned_departure: '09:30' }), option({ planned_departure: '08:10' }), option({ planned_departure: '10:05' }),
  ]

  it('steps from the earliest and latest shown departure', async () => {
    const calls: string[] = []
    const user = userEvent.setup()
    render(<ConnectionResults data={search(opts)} departAfter="08:00" onDepartAfter={(t) => calls.push(t)} />)
    await user.click(screen.getByRole('button', { name: /earlier/i }))
    await user.click(screen.getByRole('button', { name: /later connections/i }))
    expect(calls).toEqual(['05:10', '10:06'])
  })

  it('orders departures after midnight by offset from depart_after', async () => {
    const calls: string[] = []
    const user = userEvent.setup()
    const data = search([option({ planned_departure: '23:30' }), option({ planned_departure: '00:10' })])
    render(<ConnectionResults data={data} departAfter="23:00" onDepartAfter={(t) => calls.push(t)} />)
    expect(screen.getByRole('button', { name: /later connections/i })).toBeDisabled()
    expect(screen.getByText(/No later trains today/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /earlier/i }))
    expect(calls).toEqual(['20:30'])
  })

  it('explains disabled buttons', () => {
    render(<ConnectionResults data={search([option({ planned_departure: '01:00' })])} departAfter="00:00" onDepartAfter={() => {}} />)
    expect(screen.getByRole('button', { name: /earlier/i })).toHaveAttribute('title', 'No earlier trains today')
    expect(screen.getByText(/No earlier trains today\./)).toBeInTheDocument()
  })

  it('disables Later at the end of the day and Earlier at midnight', () => {
    const { unmount } = render(<ConnectionResults data={search([option({ planned_departure: '23:59' })])} departAfter="22:00" onDepartAfter={() => {}} />)
    expect(screen.getByRole('button', { name: /later connections/i })).toBeDisabled()
    unmount()
    render(<ConnectionResults data={search([option({ planned_departure: '01:00' })])} departAfter="00:00" onDepartAfter={() => {}} />)
    expect(screen.getByRole('button', { name: /earlier/i })).toBeDisabled()
  })

  it('with no options only offers Later from depart_after + 3 h', async () => {
    const calls: string[] = []
    const user = userEvent.setup()
    render(<ConnectionResults data={search([], { message: 'none' })} departAfter="08:00" onDepartAfter={(t) => calls.push(t)} />)
    expect(screen.queryByRole('button', { name: /earlier/i })).toBeNull()
    await user.click(screen.getByRole('button', { name: /later connections/i }))
    expect(calls).toEqual(['11:00'])
  })

  it('disables Later past 23:59 when empty', () => {
    render(<ConnectionResults data={search([])} departAfter="21:00" onDepartAfter={() => {}} />)
    expect(screen.getByRole('button', { name: /later connections/i })).toBeDisabled()
  })
})

describe('ConnectionResults disclaimer', () => {
  it('marks results as predictions and points to DB Navigator for live changes', () => {
    render(<ConnectionResults data={search([option({})])} departAfter="08:00" onDepartAfter={() => {}} />)
    const note = screen.getByRole('note')
    expect(note).toHaveTextContent(/prediction/i)
    expect(note).toHaveTextContent(/not a guarantee/i)
    expect(note).toHaveTextContent(/replacement bus/i)
    expect(screen.getByRole('link', { name: /DB Navigator/ })).toHaveAttribute('href', 'https://www.bahn.de/service/mobile/db-navigator')
  })

  it('shows the note even when there are no options', () => {
    render(<ConnectionResults data={search([], { message: 'none' })} departAfter="08:00" onDepartAfter={() => {}} />)
    expect(screen.getByRole('note')).toHaveTextContent(/not a guarantee/i)
  })
})

describe('ConnectionResults abroad note', () => {
  it('explains the limited data when the start or destination is abroad', () => {
    render(<ConnectionResults data={search([option({})], { to_eva: '8700011', to_name: 'Paris Est' })} departAfter="08:00" onDepartAfter={() => {}} />)
    expect(screen.getByText(/Paris Est is outside Germany/)).toBeInTheDocument()
    expect(screen.getByText(/mostly cross-border long-distance/)).toBeInTheDocument()
  })

  it('stays quiet for stations in Germany', () => {
    render(<ConnectionResults data={search([option({})])} departAfter="08:00" onDepartAfter={() => {}} />)
    expect(screen.queryByText(/outside Germany/)).not.toBeInTheDocument()
  })
})
