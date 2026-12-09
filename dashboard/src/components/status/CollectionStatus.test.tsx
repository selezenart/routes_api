import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import CollectionStatus from './CollectionStatus'

function mockFetch(body: unknown, ok = true) {
  const fn = vi.fn().mockResolvedValue({ ok, status: ok ? 200 : 500, statusText: 'x', json: async () => body })
  vi.stubGlobal('fetch', fn)
  return fn
}

const status = (minutes_since: number | null, stale = false) => ({
  last_collected_at: null,
  minutes_since,
  stale,
  stations: 21,
})

afterEach(() => vi.unstubAllGlobals())

describe('CollectionStatus', () => {
  it('shows how long ago data was updated', async () => {
    const fetchMock = mockFetch(status(7))
    render(<CollectionStatus />)
    expect(await screen.findByRole('status')).toHaveTextContent('Data updated 7 min ago')
    expect(String(fetchMock.mock.calls[0][0])).toContain('/status')
    expect(screen.getByRole('status')).not.toHaveTextContent('Collection paused')
  })

  it('warns when collection is stale', async () => {
    mockFetch(status(180, true))
    render(<CollectionStatus />)
    const el = await screen.findByRole('status')
    expect(el).toHaveTextContent('Collection paused · data updated 3 h ago')
    expect(el).toHaveClass('stale')
  })

  it('says just now and switches to hours at 120 min', async () => {
    mockFetch(status(0))
    const first = render(<CollectionStatus />)
    expect(await first.findByRole('status')).toHaveTextContent('just now')
    first.unmount()
    mockFetch(status(125))
    render(<CollectionStatus />)
    expect(await screen.findByRole('status')).toHaveTextContent('2 h ago')
  })

  it('handles an empty database', async () => {
    mockFetch(status(null, true))
    render(<CollectionStatus />)
    expect(await screen.findByRole('status')).toHaveTextContent(/^No data collected yet$/)
  })

  it('renders nothing when the request fails', async () => {
    const fetchMock = mockFetch({}, false)
    const { container } = render(<CollectionStatus />)
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled())
    await new Promise((r) => setTimeout(r, 0))
    expect(container).toBeEmptyDOMElement()
  })
})
