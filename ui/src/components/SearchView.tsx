import { useCallback, useEffect, useRef, useState } from 'react'

import { instagramRun, runSearchAgain, type RunSummary, type SearchDetail } from '../api'
import { useSearch } from '../hooks'
import { EvidencePanel } from './EvidencePanel'
import { HowChosen } from './HowChosen'
import { ProgressCard } from './ProgressCard'
import { ResultsTable } from './ResultsTable'

interface SearchViewProps {
  searchId: string
  /** True when this search was reopened for an identical question. */
  reused: boolean
  onStatusChange: () => void
  onOpenSearch: (searchId: string) => void
}

export function SearchView({ searchId, reused, onStatusChange, onOpenSearch }: SearchViewProps) {
  const { search, error, reload } = useSearch(searchId)
  const status = search?.status
  const [openRestaurant, setOpenRestaurant] = useState<{ id: string; name: string } | null>(null)
  // The control that last opened the evidence panel, refocused when it closes.
  const evidenceOpener = useRef<HTMLElement | null>(null)
  const openEvidence = useCallback((restaurantId: string, name: string) => {
    evidenceOpener.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null
    setOpenRestaurant({ id: restaurantId, name })
  }, [])
  const closeEvidence = useCallback(() => {
    setOpenRestaurant(null)
    evidenceOpener.current?.focus()
  }, [])

  // Keep the sidebar's status marker in step with this search.
  useEffect(() => {
    if (status) onStatusChange()
  }, [status, onStatusChange])

  if (error && !search) {
    return <p className="p-8 text-accent">{error}</p>
  }
  if (!search) {
    return <p className="p-8 text-muted">Loading…</p>
  }

  return (
    <div
      className={`mx-auto max-w-5xl space-y-6 px-6 py-8 ${openRestaurant ? 'lg:mr-[28rem]' : ''}`}
    >
      <header>
        <p className="text-xs uppercase tracking-wide text-muted">Search</p>
        <h2 className="font-serif text-2xl text-ink">{search.query}</h2>
      </header>
      {reused && search.status === 'completed' && (
        <ReusedNotice search={search} onOpenSearch={onOpenSearch} />
      )}
      <SearchBody search={search} onChanged={reload} onOpenRestaurant={openEvidence} />
      {openRestaurant && (
        <EvidencePanel
          key={openRestaurant.id}
          searchId={search.id}
          restaurantId={openRestaurant.id}
          restaurantName={openRestaurant.name}
          onClose={closeEvidence}
        />
      )}
    </div>
  )
}

function ReusedNotice({
  search,
  onOpenSearch,
}: {
  search: SearchDetail
  onOpenSearch: (searchId: string) => void
}) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const runAgain = async () => {
    setPending(true)
    setError(null)
    try {
      const created = await runSearchAgain(search.id)
      onOpenSearch(created.search_id)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not start a new search.')
      setPending(false)
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg bg-accent-soft px-3 py-2 text-sm text-ink">
      <span>
        {resultsAgeLabel(search.finished_at)} You asked this recently, so these results were reused
        instead of spending quota on a new run.
      </span>
      <button
        type="button"
        disabled={pending}
        onClick={() => void runAgain()}
        className="rounded-lg border border-line bg-white px-3 py-1 font-medium hover:bg-paper focus:outline-2 focus:outline-accent disabled:opacity-40"
      >
        {pending ? 'Starting…' : 'Run again'}
      </button>
      {error && (
        <span role="alert" className="text-accent">
          {error}
        </span>
      )}
    </div>
  )
}

function resultsAgeLabel(finishedAt: string | null): string {
  if (!finishedAt) return 'Earlier results.'
  const days = Math.floor((Date.now() - Date.parse(finishedAt)) / 86_400_000)
  if (days <= 0) return 'Results from earlier today.'
  return days === 1 ? 'Results from 1 day ago.' : `Results from ${days} days ago.`
}

interface SearchBodyProps {
  search: SearchDetail
  onChanged: () => void
  onOpenRestaurant: (restaurantId: string, name: string) => void
}

function SearchBody({ search, onChanged, onOpenRestaurant }: SearchBodyProps) {
  if (search.status !== 'completed') {
    const partial = search.partial_results
    return (
      <>
        <ProgressCard search={search} onChanged={onChanged} />
        {partial && partial.restaurants.length > 0 && (
          <section aria-label="Partial results" className="space-y-3">
            <p className="text-sm text-muted">
              Partial results: {partial.restaurants.length} of {search.frozen_list.length}{' '}
              restaurants scored so far, ranked against the others scored.
              {partial.unscored.length > 0 && ` Not scored yet: ${partial.unscored.join(', ')}.`}
            </p>
            <ResultsTable restaurants={partial.restaurants} onOpenRestaurant={onOpenRestaurant} />
          </section>
        )}
      </>
    )
  }
  if (search.outcome === 'out_of_scope') {
    return (
      <section className="rounded-2xl border border-line bg-white p-6">
        <h3 className="font-medium text-ink">Outside what this app covers</h3>
        <p className="mt-2 text-ink">{search.status_note}</p>
      </section>
    )
  }
  if (search.outcome === 'not_enough_discussion') {
    const candidates = search.result_snapshot?.candidates ?? []
    return (
      <>
        <section className="rounded-2xl border border-line bg-white p-6">
          <h3 className="font-medium text-ink">Not enough discussion to compare</h3>
          <p className="mt-2 text-ink">{search.status_note}</p>
        </section>
        <HowChosen
          search={search}
          defaultOpen
          restaurants={candidates.map((candidate) => ({ ...candidate, key: candidate.name }))}
        />
      </>
    )
  }
  if (search.outcome !== 'results' || !search.result_snapshot) {
    return (
      <p className="rounded-2xl border border-line bg-white p-6 text-ink">
        {search.status_note ?? 'This search finished without results.'}
      </p>
    )
  }
  const frozen = search.frozen_list.map((restaurant) => ({
    ...restaurant,
    key: restaurant.restaurant_id,
    restaurantId: restaurant.restaurant_id,
  }))
  if (search.result_snapshot.unscored) {
    return (
      <>
        <p className="rounded-lg bg-accent-soft px-3 py-2 text-sm text-ink">
          Scoring is not built yet, so these restaurants have no scores. They are the restaurants
          discussed for this search, most discussed first. Select a name to see its mentions.
        </p>
        <HowChosen
          search={search}
          restaurants={frozen}
          defaultOpen
          onOpenRestaurant={onOpenRestaurant}
        />
      </>
    )
  }
  return (
    <>
      <p className="text-sm text-muted">Restaurants discussed for this search, ranked by evidence-backed score.</p>
      <ResultsTable
        restaurants={search.result_snapshot.restaurants}
        onOpenRestaurant={onOpenRestaurant}
      />
      {search.run_summary && <RunSummaryLine summary={search.run_summary} />}
      <InstagramLine search={search} />
      <HowChosen search={search} restaurants={frozen} onOpenRestaurant={onOpenRestaurant} />
    </>
  )
}

/** What the search's Instagram scrape read, or why it was skipped. */
function InstagramLine({ search }: { search: SearchDetail }) {
  const run = instagramRun(search.counts)
  if (run === null) return null
  const posts = search.counts.instagram_posts ?? 0
  const mentions = search.counts.instagram_mentions ?? 0
  return (
    <p className="text-sm text-muted">
      {run.status !== null &&
        `Instagram: ${posts} ${posts === 1 ? 'post' : 'posts'} read, ${mentions} collected as mentions before cleaning` +
          (run.charged_usd != null
            ? `, $${run.charged_usd.toFixed(2)} charged to the Apify budget`
            : '') +
          ` (${run.actor}, build ${run.build ?? 'unknown'}). `}
      {run.note}
    </p>
  )
}

function RunSummaryLine({ summary }: { summary: RunSummary }) {
  const notEnough = summary.restaurants_not_enough_evidence
  const summarized = summary.restaurants_with_summary ?? 0
  const failed = summary.mentions_failed
  const omitted = summary.explanations_omitted ?? 0
  return (
    <p className="text-sm text-muted">
      {summary.restaurants_with_score} of {summary.restaurants_ranked} restaurants scored from{' '}
      {summary.mentions_scored} mentions
      {notEnough > 0 && `; ${notEnough} without enough evidence`}
      {summarized > 0 && ` (${summarized} summarized instead)`}
      {failed > 0 && `; ${failed} ${failed === 1 ? 'mention' : 'mentions'} the AI could not read`}
      {omitted > 0 && `; ${omitted} ${omitted === 1 ? 'explanation' : 'explanations'} left out`}
      . Read by {summary.model} with prompt {summary.prompt_version}.
    </p>
  )
}
