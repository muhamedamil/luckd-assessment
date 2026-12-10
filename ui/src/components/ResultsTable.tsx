import { useMemo, useState } from 'react'

import { type AspectResult, READINGS, type RestaurantResult } from '../api'
import {
  basisNote,
  describeThinEvidence,
  filterRestaurants,
  formatScore,
  HOW_CALCULATED,
  sortRestaurants,
  splitByHeadline,
  type SortKey,
} from '../results'
import { ConfidenceBadge, HowCalculated, InstagramCoverageChip, TooFewToScore } from './ScoreParts'

const COLUMNS: { key: SortKey; label: string; howCalculated?: string }[] = [
  { key: 'rank', label: '#', howCalculated: HOW_CALCULATED.ranking },
  { key: 'headline', label: 'Overall', howCalculated: HOW_CALCULATED.headline },
  { key: 'quality', label: 'Quality', howCalculated: HOW_CALCULATED.aspect },
  { key: 'taste', label: 'Taste', howCalculated: HOW_CALCULATED.aspect },
  { key: 'value', label: 'Value', howCalculated: HOW_CALCULATED.aspect },
  { key: 'mentions', label: 'Mentions' },
]

interface ResultsTableProps {
  restaurants: RestaurantResult[]
  /** Opens a restaurant's evidence panel. */
  onOpenRestaurant: (restaurantId: string, name: string) => void
}

/**
 * The ranked restaurants as a sortable table, then the restaurants without
 * enough evidence for a score, each with what its mentions say.
 */
export function ResultsTable({ restaurants, onOpenRestaurant }: ResultsTableProps) {
  const [filterText, setFilterText] = useState('')
  const [sortKey, setSortKey] = useState<SortKey>('rank')

  const { ranked, alsoMentioned } = useMemo(
    () => splitByHeadline(filterRestaurants(restaurants, filterText)),
    [restaurants, filterText],
  )
  const visible = useMemo(() => sortRestaurants(ranked, sortKey), [ranked, sortKey])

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
                  className="whitespace-nowrap px-3 py-2 font-medium"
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
                  {column.howCalculated && (
                    <HowCalculated
                      text={column.howCalculated}
                      label={`How is ${column.label === '#' ? 'the ranking' : column.label} calculated?`}
                    />
                  )}
                </th>
              ))}
              <th scope="col" className="px-3 py-2 font-medium">
                Confidence
                <HowCalculated text={HOW_CALCULATED.confidence} label="How is confidence decided?" />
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
                  <RestaurantName restaurant={restaurant} onOpenRestaurant={onOpenRestaurant} />
                </td>
                <td className="px-3 py-2 text-muted">{restaurant.rank}</td>
                <td className="px-3 py-2">
                  <span className="font-semibold text-ink">{formatScore(restaurant.headline.score)}</span>
                  {basisNote(restaurant.headline.basis) && (
                    <div className="whitespace-nowrap text-xs text-muted">
                      {basisNote(restaurant.headline.basis)}
                    </div>
                  )}
                </td>
                <AspectCell aspect={restaurant.aspects.quality} />
                <AspectCell aspect={restaurant.aspects.taste} />
                <AspectCell aspect={restaurant.aspects.value} />
                <td className="px-3 py-2">{restaurant.mention_count}</td>
                <td className="px-3 py-2">
                  <ConfidenceBadge confidence={restaurant.headline.confidence} />
                </td>
                <td className="px-3 py-2">
                  <InstagramCoverageChip coverage={restaurant.instagram_coverage} />
                </td>
              </tr>
            ))}
            {visible.length === 0 && (
              <tr>
                <td colSpan={COLUMNS.length + 3} className="px-3 py-6 text-center text-muted">
                  {filterText.trim()
                    ? `No scored restaurants match “${filterText}”.`
                    : 'No restaurant has enough evidence for a score.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {alsoMentioned.length > 0 && (
        <AlsoMentioned restaurants={alsoMentioned} onOpenRestaurant={onOpenRestaurant} />
      )}
    </section>
  )
}

/** Restaurants without enough evidence: what was said, never a score. */
function AlsoMentioned({ restaurants, onOpenRestaurant }: ResultsTableProps) {
  return (
    <section aria-labelledby="also-mentioned-heading" className="mt-6">
      <h3 id="also-mentioned-heading" className="text-sm font-medium text-ink">
        Also mentioned: too few opinions to score ({restaurants.length})
      </h3>
      <p className="mt-1 text-xs text-muted">
        A score needs at least 3 people agreeing on an aspect or on the place overall. These have
        fewer, so they get a summary of what was said instead of a score.
      </p>
      <ul className="mt-3 space-y-2">
        {restaurants.map((restaurant) => (
          <li key={restaurant.id} className="rounded-xl border border-line bg-white px-4 py-3 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <RestaurantName restaurant={restaurant} onOpenRestaurant={onOpenRestaurant} />
              <span className="text-xs text-muted">{evidenceCount(restaurant)}</span>
            </div>
            <ThinEvidenceChips restaurant={restaurant} />
            <p className="mt-1 text-ink">
              {restaurant.summary
                ? restaurant.summary.sentences.map((sentence) => sentence.text).join(' ')
                : restaurant.mention_count > 0
                  ? 'No summary yet.'
                  : 'No mentions were collected.'}
            </p>
          </li>
        ))}
      </ul>
    </section>
  )
}

function evidenceCount(restaurant: RestaurantResult): string {
  const mentions = `${restaurant.mention_count} ${restaurant.mention_count === 1 ? 'mention' : 'mentions'}`
  const people = restaurant.summary?.opinion_authors
  if (people === undefined) return mentions
  return `${mentions} · ${people} ${people === 1 ? 'person' : 'people'} gave an opinion`
}

function RestaurantName({
  restaurant,
  onOpenRestaurant,
}: {
  restaurant: RestaurantResult
  onOpenRestaurant: ResultsTableProps['onOpenRestaurant']
}) {
  return (
    <div>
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
    </div>
  )
}

/** A score, or which way too few opinions lean and how many people gave them. */
function AspectCell({ aspect }: { aspect: AspectResult }) {
  if (aspect.score !== null) {
    return <td className="px-3 py-2">{formatScore(aspect.score)}</td>
  }
  const thin = describeThinEvidence(aspect)
  return (
    <td className="px-3 py-2 text-xs text-muted">
      {aspect.note ? (
        <>
          <div className="min-w-40 text-ink">{aspect.note.text}</div>
          <TooFewToScore />
        </>
      ) : thin ? (
        <>
          <div className="whitespace-nowrap text-ink">{thin.lean}</div>
          <TooFewToScore people={thin.people} />
        </>
      ) : (
        'Not discussed'
      )}
    </td>
  )
}

const READING_CHIP_LABELS = { quality: 'Quality', taste: 'Taste', value: 'Value', overall: 'Overall' }

/** For an unscored restaurant: each reading's lean, from the few opinions there are. */
function ThinEvidenceChips({ restaurant }: { restaurant: RestaurantResult }) {
  const chips = READINGS.flatMap((reading) => {
    const result = reading === 'overall' ? restaurant.overall : restaurant.aspects[reading]
    if (result?.note) return [{ reading, text: `${READING_CHIP_LABELS[reading]}: ${result.note.text}` }]
    const thin = result ? describeThinEvidence(result) : null
    return thin ? [{ reading, text: `${READING_CHIP_LABELS[reading]}: ${thin.lean.toLowerCase()} (${thin.people})` }] : []
  })
  if (chips.length === 0) return null
  return (
    <ul className="mt-2 flex flex-wrap gap-1" aria-label="What the few opinions say">
      {chips.map((chip) => (
        <li key={chip.reading} className="rounded-full bg-paper px-2 py-0.5 text-xs text-ink">
          {chip.text}
        </li>
      ))}
    </ul>
  )
}
