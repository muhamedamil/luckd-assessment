import { useMemo, useState } from 'react'

import type { ConfidenceLabel, RestaurantResult } from '../api'
import { filterRestaurants, formatScore, sortRestaurants, type SortKey } from '../results'

const COLUMNS: { key: SortKey; label: string }[] = [
  { key: 'rank', label: '#' },
  { key: 'headline', label: 'Overall' },
  { key: 'quality', label: 'Quality' },
  { key: 'taste', label: 'Taste' },
  { key: 'value', label: 'Value' },
  { key: 'mentions', label: 'Mentions' },
]

const CONFIDENCE_STYLES: Record<ConfidenceLabel, string> = {
  high: 'bg-emerald-100 text-emerald-900',
  medium: 'bg-sky-100 text-sky-900',
  low: 'bg-amber-100 text-amber-900',
  insufficient: 'bg-stone-200 text-stone-700',
}

interface ResultsTableProps {
  restaurants: RestaurantResult[]
  /** Opens a restaurant's evidence panel. */
  onOpenRestaurant: (restaurantId: string, name: string) => void
}

export function ResultsTable({ restaurants, onOpenRestaurant }: ResultsTableProps) {
  const [filterText, setFilterText] = useState('')
  const [sortKey, setSortKey] = useState<SortKey>('rank')

  const visible = useMemo(
    () => sortRestaurants(filterRestaurants(restaurants, filterText), sortKey),
    [restaurants, filterText, sortKey],
  )

  return (
    <section aria-label="Results">
      <label htmlFor="results-filter" className="text-sm text-muted">
        Filter by name, area or cuisine
      </label>
      <input
        id="results-filter"
        value={filterText}
        onChange={(event) => setFilterText(event.target.value)}
        placeholder="e.g. Koramangala, biryani"
        className="mt-1 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm outline-none focus:border-accent"
      />

      <div className="mt-4 overflow-x-auto rounded-2xl border border-line bg-white">
        <table className="w-full text-sm">
          <thead className="border-b border-line text-left text-muted">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">
                Restaurant
              </th>
              {COLUMNS.map((column) => (
                <th
                  key={column.key}
                  scope="col"
                  aria-sort={sortKey === column.key ? (column.key === 'rank' ? 'ascending' : 'descending') : 'none'}
                  className="px-3 py-2 font-medium"
                >
                  <button
                    type="button"
                    onClick={() => setSortKey(column.key)}
                    className={`hover:text-ink focus:outline-2 focus:outline-accent ${
                      sortKey === column.key ? 'text-ink underline' : ''
                    }`}
                  >
                    {column.label}
                  </button>
                </th>
              ))}
              <th scope="col" className="px-3 py-2 font-medium">
                Confidence
              </th>
              <th scope="col" className="px-3 py-2 font-medium">
                Instagram
              </th>
            </tr>
          </thead>
          <tbody>
            {visible.map((restaurant) => (
              <tr key={restaurant.id} className="border-b border-line last:border-0">
                <td className="px-3 py-2">
                  <button
                    type="button"
                    onClick={() => onOpenRestaurant(restaurant.id, restaurant.name)}
                    aria-label={`${restaurant.name}: show evidence`}
                    className="text-left font-medium text-ink underline decoration-line underline-offset-2 hover:decoration-accent focus:outline-2 focus:outline-accent"
                  >
                    {restaurant.name}
                  </button>
                  <div className="text-xs text-muted">
                    {[restaurant.area, restaurant.cuisine].filter(Boolean).join(' · ')}
                  </div>
                </td>
                <td className="px-3 py-2 text-muted">{restaurant.rank}</td>
                <ScoreCell score={restaurant.headline.score} strong />
                <ScoreCell score={restaurant.aspects.quality.score} />
                <ScoreCell score={restaurant.aspects.taste.score} />
                <ScoreCell score={restaurant.aspects.value.score} />
                <td className="px-3 py-2">{restaurant.mention_count}</td>
                <td className="px-3 py-2">
                  <span className={`rounded-full px-2 py-0.5 text-xs ${CONFIDENCE_STYLES[restaurant.headline.confidence]}`}>
                    {restaurant.headline.confidence}
                  </span>
                </td>
                <td className="px-3 py-2 text-xs text-muted">{restaurant.instagram_coverage}</td>
              </tr>
            ))}
            {visible.length === 0 && (
              <tr>
                <td colSpan={COLUMNS.length + 3} className="px-3 py-6 text-center text-muted">
                  No restaurants match “{filterText}”.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function ScoreCell({ score, strong = false }: { score: number | null; strong?: boolean }) {
  if (score === null) {
    return <td className="px-3 py-2 text-xs text-muted">{formatScore(score)}</td>
  }
  return <td className={`px-3 py-2 ${strong ? 'font-semibold text-ink' : ''}`}>{formatScore(score)}</td>
}
