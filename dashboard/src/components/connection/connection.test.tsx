import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { ConnectionLeg, ConnectionOption } from '../../api/client'
import ConnectionCard from './ConnectionCard'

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
    expect(screen.getByText(/12 runs/)).toBeInTheDocument()
    expect(screen.getByText(/75%/)).toBeInTheDocument()
    expect(screen.queryByText(/missed/i)).toBeNull()
  })

  it('renders a transfer with slack and risk, and tolerates nulls', () => {
    const o = option({
      transfers: 1, transfer_minutes: [7], missed_transfer_share: 0.125, on_time_share: null,
      legs: [leg(), leg({ line: 'RE 8', from_name: 'Köln', to_name: 'Aachen', avg_arrival_delay_minutes: null, on_time_share: null })],
    })
    render(<ConnectionCard option={o} index={1} />)
    expect(screen.getByText(/1 transfer/)).toBeInTheDocument()
    expect(screen.getByText(/7 min to change/)).toBeInTheDocument()
    expect(screen.getByText(/13% chance of missing/)).toBeInTheDocument()
    expect(screen.getAllByText(/n\/a/).length).toBeGreaterThan(0)
  })
})
