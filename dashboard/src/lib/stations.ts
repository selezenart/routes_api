// Country of a station from the UIC country code that starts its EVA number.
const COUNTRIES: Record<string, string> = {
  '80': 'DE',
  '81': 'AT',
  '84': 'NL',
  '85': 'CH',
  '87': 'FR',
  '54': 'CZ',
}

export function countryOf(eva: string): string | null {
  return COUNTRIES[eva.slice(0, 2)] ?? null
}

/** Abroad = a known non-German country. Only DB-reported trains (mostly long-distance) exist there. */
export function isAbroad(eva: string): boolean {
  const country = countryOf(eva)
  return country !== null && country !== 'DE'
}

export function stationLabel(eva: string, name: string): string {
  return isAbroad(eva) ? `${name} (${countryOf(eva)})` : name
}
