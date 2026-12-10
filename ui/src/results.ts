// Pure helpers for the results table: filtering, sorting and formatting.

import type { AspectResult, Reading, RestaurantResult } from './api'

/** One-sentence answers to "How is this calculated?", shown on every score. */
export const HOW_CALCULATED = {
  aspect:
    'Each mention’s sentiment (−1 to 1) is weighted by how sure the AI is (less for sarcasm or ' +
    'hedging), its upvotes (at most double), 1/√n for an author’s n mentions and half for ' +
    'hearsay, with promos at zero; the weighted average is pulled toward neutral (5.0) as if ' +
    'every restaurant had 5 extra neutral mentions, then shown on a 0–10 scale.',
  overall:
    'From each mention’s verdict on the place as a whole (“must visit”, “overhyped”), weighted ' +
    'and pulled toward neutral like an aspect. It is the overall score only when no aspect ' +
    'has enough evidence.',
  headline:
    'Quality counts 40%, taste 40% and value 20%, shared out over the aspects with enough ' +
    'evidence; with none of those, the overall verdict’s score when it has enough evidence; ' +
    'otherwise there is no overall score.',
  confidence:
    'From the effective number of independent mentions (n_eff) and distinct authors: under 3 of ' +
    'either is not enough evidence, under 6 is low, under 15 medium, otherwise high, and ' +
    'evidence from one platform only needs 25 to be high.',
  ranking:
    'Scores built from two or more aspects rank first, then those from one aspect, then ' +
    'those from the overall verdict only, each group by score, ties going to more evidence. ' +
    'Restaurants without enough evidence are listed below, unscored.',
} as const

const READING_NAMES: Record<Reading, string> = {
  quality: 'quality',
  taste: 'taste',
  value: 'value',
  overall: 'overall verdict',
}

/** "taste only" or "overall verdict only" for a narrow headline; empty otherwise. */
export function basisNote(basis: Reading[] | undefined): string {
  return basis && basis.length === 1 ? READING_NAMES[basis[0]] + ' only' : ''
}

/** Restaurants with a headline, and those listed below them unscored. */
export function splitByHeadline(restaurants: RestaurantResult[]): {
  ranked: RestaurantResult[]
  alsoMentioned: RestaurantResult[]
} {
  return {
    ranked: restaurants.filter((restaurant) => restaurant.headline.score !== null),
    alsoMentioned: restaurants.filter((restaurant) => restaurant.headline.score === null),
  }
}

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

/**
 * What too little evidence still says, without a score: which way the
 * opinions lean and how many people gave them ("Leans positive", "2 people").
 * Null when no mention discusses it.
 */
export function describeThinEvidence(
  aspect: AspectResult,
): { lean: string; people: string } | null {
  const { positive, neutral, negative, n_authors: authors } = aspect
  if (positive + neutral + negative === 0) return null
  const lean =
    positive > negative
      ? 'Leans positive'
      : negative > positive
        ? 'Leans negative'
        : positive > 0
          ? 'Mixed'
          : 'Neutral'
  return { lean, people: `${authors} ${authors === 1 ? 'person' : 'people'}` }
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
