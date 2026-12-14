/** The Canadian co-op terms: winter (Jan–Apr), summer (May–Aug), fall (Sep–Dec). */
export const SEASONS = [
  { id: 'winter', label: 'Winter (Jan–Apr)' },
  { id: 'summer', label: 'Summer (May–Aug)' },
  { id: 'fall', label: 'Fall (Sep–Dec)' },
] as const

export type Season = (typeof SEASONS)[number]['id']

/** The term after the current one: the one students are usually applying for. */
export function nextTerm(today = new Date()): { season: Season; year: number } {
  const month = today.getMonth() // 0 = January
  const year = today.getFullYear()
  if (month < 4) return { season: 'summer', year }
  if (month < 8) return { season: 'fall', year }
  return { season: 'winter', year: year + 1 }
}
