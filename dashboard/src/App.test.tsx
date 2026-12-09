import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import App from './App'

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('App shell', () => {
  it('opens on the search page', () => {
    renderAt('/')
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/connection/i)
  })

  it('credits Deutsche Bahn data under CC BY 4.0 on every page', () => {
    renderAt('/stations')
    expect(screen.getByRole('contentinfo')).toHaveTextContent('CC BY 4.0')
    expect(screen.getByRole('link', { name: 'CC BY 4.0' })).toHaveAttribute(
      'href',
      'https://creativecommons.org/licenses/by/4.0/',
    )
  })

  it('shows a not-found message for unknown paths', () => {
    renderAt('/nope')
    expect(screen.getByText('Page not found.')).toBeInTheDocument()
  })
})

describe('disclaimer', () => {
  it('says on every page that figures are predictions and points to the official DB apps', () => {
    renderAt('/stations')
    const footer = screen.getByRole('contentinfo')
    expect(footer).toHaveTextContent(/not a guarantee/i)
    expect(footer).toHaveTextContent(/DB Navigator/)
  })
})
