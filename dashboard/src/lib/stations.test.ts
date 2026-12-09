import { describe, expect, it } from 'vitest'
import { countryOf, isAbroad, stationLabel } from './stations'

describe('station country from the UIC prefix of the EVA number', () => {
  it('recognises German and foreign stations', () => {
    expect(countryOf('8000096')).toBe('DE')
    expect(countryOf('8700011')).toBe('FR')
    expect(countryOf('5400014')).toBe('CZ')
    expect(countryOf('8400058')).toBe('NL')
    expect(countryOf('8500010')).toBe('CH')
    expect(countryOf('8100002')).toBe('AT')
    expect(countryOf('9900001')).toBeNull()
  })

  it('marks only foreign stations as abroad', () => {
    expect(isAbroad('8000096')).toBe(false)
    expect(isAbroad('8700011')).toBe(true)
    expect(isAbroad('9900001')).toBe(false)
  })

  it('adds the country code to foreign station names only', () => {
    expect(stationLabel('8700011', 'Paris Est')).toBe('Paris Est (FR)')
    expect(stationLabel('8000096', 'Stuttgart Hbf')).toBe('Stuttgart Hbf')
  })
})
