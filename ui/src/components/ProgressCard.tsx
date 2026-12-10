import { useState } from 'react'

import { cancelSearch, isActive, type QueryThreads, retrySearch, type SearchDetail } from '../api'
import { useNow } from '../hooks'
import { formatElapsed } from '../results'

const COUNT_LABELS: Record<string, string> = {
  variations: 'question variations',
  threads_found: 'Reddit threads collected',
  comments_found: 'comments collected',
  names_found: 'restaurant names found',
  restaurants_frozen: 'restaurants frozen',
  restaurants_collected: 'restaurants searched by name',
  mentions_collected: 'mentions collected',
  restaurants_reused: 'restaurants reused',
  instagram_posts: 'Instagram posts read',
  instagram_mentions: 'Instagram mentions collected',
  mentions_kept: 'mentions kept after cleaning',
  mentions_excluded: 'mentions excluded (promos, duplicates, …)',
  mentions_scored: 'mentions scored',
  mentions_failed: 'mentions the AI could not read',
  restaurants_scored: 'restaurants scored',
}

const FREE_TIER_NOTICE =
  'This app runs on free API tiers with strict rate limits, so a new search can take ' +
  '10-15 minutes. You can leave this page and come back; the search keeps running.'

interface ProgressCardProps {
  search: SearchDetail
  /** Called after Cancel or Retry so the view reloads the search. */
  onChanged: () => void
}

export function ProgressCard({ search, onChanged }: ProgressCardProps) {
  const active = isActive(search.status)
  const now = useNow(active)
  const elapsedUntil = search.finished_at ? Date.parse(search.finished_at) : now

  return (
    <section className="rounded-2xl border border-line bg-white p-6 shadow-sm" aria-live="polite">
      <div className="flex items-baseline justify-between">
        <h3 className="font-medium text-ink">{headingFor(search)}</h3>
        {search.started_at && (
          <span className="text-sm text-muted">
            Elapsed {formatElapsed(search.started_at, elapsedUntil)}
          </span>
        )}
      </div>

      {search.status === 'queued' && search.queue_position !== null && (
        <p className="mt-3 text-sm text-muted">{queueMessage(search.queue_position)}</p>
      )}

      {search.status_note && (
        <p role="status" className="mt-3 rounded-lg bg-accent-soft px-3 py-2 text-sm text-ink">
          {search.status_note}
          {search.status === 'paused' && search.resume_at && (
            <> Expected to resume around {formatLocalTime(search.resume_at)}.</>
          )}
        </p>
      )}

      <ol className="mt-5 space-y-2">
        {search.stages.map((stage, index) => {
          const done = index < search.stages_completed
          const current = active && index === search.stages_completed
          return (
            <li key={stage.key} className="flex items-center gap-3 text-sm">
              <span
                aria-hidden="true"
                className={`flex h-5 w-5 items-center justify-center rounded-full text-xs ${
                  done
                    ? 'bg-accent text-white'
                    : current
                      ? 'animate-pulse border-2 border-accent'
                      : 'border border-line'
                }`}
              >
                {done ? '✓' : ''}
              </span>
              <span className={done ? 'text-ink' : current ? 'font-medium text-ink' : 'text-muted'}>
                {stage.label}
              </span>
              <span className="sr-only">{done ? '(done)' : current ? '(in progress)' : '(pending)'}</span>
            </li>
          )
        })}
      </ol>

      {search.threads_per_query.length > 0 ? (
        <ThreadsPerQuery threadsPerQuery={search.threads_per_query} />
      ) : (
        <VariationsList variations={search.variations} />
      )}

      <CountsList counts={search.counts} />

      {active && <p className="mt-5 text-xs text-muted">{FREE_TIER_NOTICE}</p>}

      <SearchActions search={search} onChanged={onChanged} />
    </section>
  )
}

/** Cancel for an active search, Retry for a failed one. */
function SearchActions({ search, onChanged }: ProgressCardProps) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const act = async (action: (searchId: string) => Promise<unknown>) => {
    setPending(true)
    setError(null)
    try {
      await action(search.id)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'That did not work. Try again.')
    } finally {
      setPending(false)
      onChanged()
    }
  }

  const canCancel = isActive(search.status)
  const canRetry = search.status === 'failed'
  if (!canCancel && !canRetry) return null

  return (
    <div className="mt-5 flex items-center gap-3">
      {canRetry && (
        <button
          type="button"
          disabled={pending}
          onClick={() => void act(retrySearch)}
          className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white focus:outline-2 focus:outline-accent disabled:opacity-40"
        >
          {pending ? 'Retrying…' : 'Retry'}
        </button>
      )}
      {canCancel && (
        <button
          type="button"
          disabled={pending}
          onClick={() => void act(cancelSearch)}
          className="rounded-lg border border-line px-4 py-2 text-sm text-ink hover:bg-paper focus:outline-2 focus:outline-accent disabled:opacity-40"
        >
          {pending ? 'Cancelling…' : 'Cancel search'}
        </button>
      )}
      {error && (
        <p role="alert" className="text-sm text-accent">
          {error}
        </p>
      )}
    </div>
  )
}

function queueMessage(ahead: number): string {
  if (ahead === 0) return 'Your search is next in line.'
  return ahead === 1 ? '1 search ahead of yours.' : `${ahead} searches ahead of yours.`
}

/** The rewordings searched alongside the question itself. */
function VariationsList({ variations }: { variations: string[] }) {
  if (variations.length === 0) return null
  return (
    <div className="mt-5 text-sm">
      <p className="text-muted">Also searching for:</p>
      <ul className="mt-1 flex flex-wrap gap-2">
        {variations.map((variation) => (
          <li key={variation} className="rounded-full border border-line bg-paper px-3 py-1 text-ink">
            {variation}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Each Reddit query with the number of kept threads it found. */
function ThreadsPerQuery({ threadsPerQuery }: { threadsPerQuery: QueryThreads[] }) {
  return (
    <div className="mt-5 text-sm">
      <p className="text-muted">Searched Reddit for:</p>
      <ul className="mt-1 flex flex-wrap gap-2">
        {threadsPerQuery.map(({ query, threads }) => (
          <li key={query} className="rounded-full border border-line bg-paper px-3 py-1 text-ink">
            {query}{' '}
            <span className="text-muted">
              · {threads} {threads === 1 ? 'thread' : 'threads'}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function CountsList({ counts }: { counts: Record<string, number> }) {
  const entries = Object.entries(counts).filter(([key]) => key in COUNT_LABELS)
  if (entries.length === 0) return null
  return (
    <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
      {entries.map(([key, value]) => (
        <div key={key} className="flex gap-1">
          <dt className="sr-only">{COUNT_LABELS[key]}</dt>
          <dd>
            <span className="font-medium text-ink">{value.toLocaleString()}</span>{' '}
            <span className="text-muted">{COUNT_LABELS[key]}</span>
          </dd>
        </div>
      ))}
    </dl>
  )
}

function headingFor(search: SearchDetail): string {
  switch (search.status) {
    case 'queued':
      return 'Waiting to start'
    case 'running':
      return 'Working on your search'
    case 'paused':
      return 'Paused'
    case 'failed':
      return 'This search stopped'
    case 'cancelled':
      return 'Cancelled'
    default:
      return 'Finished'
  }
}

function formatLocalTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    weekday: 'short',
    hour: 'numeric',
    minute: '2-digit',
  })
}
