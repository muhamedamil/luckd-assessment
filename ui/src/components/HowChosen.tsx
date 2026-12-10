import type { SearchDetail } from '../api'

/** One row of the discovery table: a restaurant and how much it was discussed. */
export interface DiscussedRestaurant {
  key: string
  /** Set for frozen restaurants, whose evidence can be opened. */
  restaurantId?: string
  rank: number
  name: string
  area: string | null
  threads: number
  authors: number
  upvotes: number
  /** Shown only for a search that stopped before freezing. */
  qualifies?: boolean
}

interface HowChosenProps {
  search: SearchDetail
  restaurants: DiscussedRestaurant[]
  /** Open by default when there is nothing else to show yet. */
  defaultOpen?: boolean
  /** Opens a restaurant's evidence; names become buttons when set. */
  onOpenRestaurant?: (restaurantId: string, name: string) => void
}

/**
 * Explains how the restaurants were picked: the queries searched, the threads
 * found, the names discovered, and each restaurant's discussion counts.
 */
export function HowChosen({
  search,
  restaurants,
  defaultOpen = false,
  onOpenRestaurant,
}: HowChosenProps) {
  const threadsFound = search.counts.threads_found ?? 0
  const namesFound = search.counts.names_found ?? 0
  const showQualifies = restaurants.some((restaurant) => restaurant.qualifies !== undefined)

  return (
    <details open={defaultOpen} className="rounded-2xl border border-line bg-white p-6">
      <summary className="cursor-pointer font-medium text-ink focus:outline-2 focus:outline-accent">
        How were these chosen?
      </summary>
      <div className="mt-4 space-y-4 text-sm text-ink">
        <p>
          Reddit was searched for your question and two rewordings of it. The {threadsFound}{' '}
          {threadsFound === 1 ? 'thread' : 'threads'} found were read for restaurant names, and{' '}
          {namesFound} {namesFound === 1 ? 'restaurant was' : 'restaurants were'} named. Spellings of
          one place were merged. Restaurants are ranked by how many threads discuss them, then by how
          many different people, then by upvotes. To be chosen, a restaurant must come up in at
          least 2 threads from at least 2 people. Ranking is by how much a place is discussed, not
          by whether people liked it.
        </p>

        {search.threads_per_query.length > 0 && (
          <div>
            <h4 className="font-medium">Searched for</h4>
            <ul className="mt-1 space-y-0.5 text-muted">
              {search.threads_per_query.map(({ query, threads }) => (
                <li key={query}>
                  “{query}” · {threads} {threads === 1 ? 'thread' : 'threads'}
                </li>
              ))}
            </ul>
          </div>
        )}

        {restaurants.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full">
              <caption className="sr-only">Restaurants and how much they were discussed</caption>
              <thead className="border-b border-line text-left text-muted">
                <tr>
                  <th scope="col" className="px-2 py-1 font-medium">#</th>
                  <th scope="col" className="px-2 py-1 font-medium">Restaurant</th>
                  <th scope="col" className="px-2 py-1 font-medium">Threads</th>
                  <th scope="col" className="px-2 py-1 font-medium">People</th>
                  <th scope="col" className="px-2 py-1 font-medium">Upvotes</th>
                  {showQualifies && (
                    <th scope="col" className="px-2 py-1 font-medium">Enough discussion</th>
                  )}
                </tr>
              </thead>
              <tbody>
                {restaurants.map((restaurant) => (
                  <tr key={restaurant.key} className="border-b border-line last:border-0">
                    <td className="px-2 py-1 text-muted">{restaurant.rank}</td>
                    <td className="px-2 py-1">
                      <RestaurantName restaurant={restaurant} onOpen={onOpenRestaurant} />
                      {restaurant.area && (
                        <span className="text-xs text-muted"> · {restaurant.area}</span>
                      )}
                    </td>
                    <td className="px-2 py-1">{restaurant.threads}</td>
                    <td className="px-2 py-1">{restaurant.authors}</td>
                    <td className="px-2 py-1">{restaurant.upvotes.toLocaleString()}</td>
                    {showQualifies && (
                      <td className="px-2 py-1 text-muted">{restaurant.qualifies ? 'Yes' : 'No'}</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </details>
  )
}

function RestaurantName({
  restaurant,
  onOpen,
}: {
  restaurant: DiscussedRestaurant
  onOpen?: (restaurantId: string, name: string) => void
}) {
  const { restaurantId, name } = restaurant
  if (!onOpen || !restaurantId) {
    return <span className="font-medium">{name}</span>
  }
  return (
    <button
      type="button"
      onClick={() => onOpen(restaurantId, name)}
      aria-label={`${name}: show evidence`}
      className="font-medium text-ink underline decoration-line underline-offset-2 hover:decoration-accent focus:outline-2 focus:outline-accent"
    >
      {name}
    </button>
  )
}
