import { isActive, type SearchDetail } from '../api'
import { useNow } from '../hooks'
import { formatElapsed } from '../results'

const COUNT_LABELS: Record<string, string> = {
  variations: 'question variations',
  threads_found: 'Reddit threads',
  comments_found: 'comments read',
  names_found: 'restaurant names found',
  restaurants_frozen: 'restaurants frozen',
  mentions_collected: 'mentions collected',
  restaurants_reused: 'restaurants reused',
  mentions_kept: 'mentions kept after cleaning',
  mentions_scored: 'mentions scored',
}

const FREE_TIER_NOTICE =
  'This app runs on free API tiers with strict rate limits, so a new search can take ' +
  '10-15 minutes. You can leave this page and come back; the search keeps running.'

export function ProgressCard({ search }: { search: SearchDetail }) {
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

      <CountsList counts={search.counts} />

      {active && <p className="mt-5 text-xs text-muted">{FREE_TIER_NOTICE}</p>}
    </section>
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
