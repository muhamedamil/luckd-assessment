import type { SearchStatus, SearchSummary } from '../api'
import { UsageFooter } from './UsageFooter'

const STATUS_LABELS: Record<SearchStatus, string> = {
  queued: 'Queued',
  running: 'Running',
  paused: 'Paused',
  completed: 'Done',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

interface SidebarProps {
  searches: SearchSummary[]
  selectedId: string | null
  error: string | null
  onNewSearch: () => void
  onSelect: (id: string) => void
  evaluationOpen: boolean
  onOpenEvaluation: () => void
}

export function Sidebar({
  searches,
  selectedId,
  error,
  onNewSearch,
  onSelect,
  evaluationOpen,
  onOpenEvaluation,
}: SidebarProps) {
  return (
    <aside className="flex w-72 shrink-0 flex-col border-r border-line bg-sidebar" aria-label="Searches">
      <div className="p-4">
        <h1 className="font-serif text-lg text-ink">Bengaluru Restaurant Search</h1>
        <button
          type="button"
          onClick={onNewSearch}
          className="mt-4 w-full rounded-lg border border-line bg-paper px-3 py-2 text-left text-sm font-medium hover:bg-white focus:outline-2 focus:outline-accent"
        >
          + New search
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 pb-4" aria-label="Past searches">
        {error && <p className="px-2 text-sm text-accent">{error}</p>}
        {searches.length === 0 && !error && (
          <p className="px-2 text-sm text-muted">No searches yet.</p>
        )}
        <ul className="space-y-1">
          {searches.map((search) => (
            <li key={search.id}>
              <button
                type="button"
                onClick={() => onSelect(search.id)}
                aria-current={search.id === selectedId ? 'page' : undefined}
                className={`w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-paper focus:outline-2 focus:outline-accent ${
                  search.id === selectedId ? 'bg-paper font-medium' : ''
                }`}
              >
                <span className="line-clamp-2">{search.query}</span>
                <span className="mt-0.5 block text-xs text-muted">{STATUS_LABELS[search.status]}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>

      <div className="border-t border-line px-2 py-2">
        <button
          type="button"
          onClick={onOpenEvaluation}
          aria-current={evaluationOpen ? 'page' : undefined}
          className={`w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-paper focus:outline-2 focus:outline-accent ${
            evaluationOpen ? 'bg-paper font-medium' : ''
          }`}
        >
          Run evaluation
          <span className="mt-0.5 block text-xs text-muted">How reliable are the scores?</span>
        </button>
      </div>
      <UsageFooter />
    </aside>
  )
}
