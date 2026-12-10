// Pure helpers for the results table: filtering, sorting and formatting.

import type { RestaurantResult } from './api'

export type SortKey = 'rank' | 'headline' | 'quality' | 'taste' | 'value' | 'mentions'

export function filterRestaurants(
  restaurants: RestaurantResult[],
  filterText: string,
): RestaurantResult[] {
  const needle = filterText.trim().toLowerCase()
  if (!needle) return restaurants
  return restaurants.filter((restaurant) =>
    [restaurant.name, restaurant.area, restaurant.cuisine].some((field) =>
      (field ?? '').toLowerCase().includes(needle),
    ),
  )
}

function sortValue(restaurant: RestaurantResult, key: SortKey): number | null {
  switch (key) {
    case 'rank':
      return restaurant.rank
    case 'headline':
      return restaurant.headline.score
    case 'mentions':
      return restaurant.mention_count
    default:
      return restaurant.aspects[key].score
  }
}

/** Sort by a column; restaurants without a score always sort last. */
export function sortRestaurants(
  restaurants: RestaurantResult[],
  key: SortKey,
): RestaurantResult[] {
  const ascending = key === 'rank'
  return [...restaurants].sort((a, b) => {
    const left = sortValue(a, key)
    const right = sortValue(b, key)
    if (left === null && right === null) return a.rank - b.rank
    if (left === null) return 1
    if (right === null) return -1
    const difference = ascending ? left - right : right - left
    return difference !== 0 ? difference : a.rank - b.rank
  })
}

export function formatScore(score: number | null): string {
  return score === null ? 'Not enough evidence' : score.toFixed(1)
}

export function formatElapsed(fromIso: string, toMs: number): string {
  const seconds = Math.max(0, Math.floor((toMs - Date.parse(fromIso)) / 1000))
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return minutes > 0 ? `${minutes}m ${rest}s` : `${rest}s`
}
