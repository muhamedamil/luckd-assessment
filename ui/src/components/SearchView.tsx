import { useEffect } from 'react'

import type { SearchDetail } from '../api'
import { useSearch } from '../hooks'
import { ProgressCard } from './ProgressCard'
import { ResultsTable } from './ResultsTable'

interface SearchViewProps {
  searchId: string
  onStatusChange: () => void
}

export function SearchView({ searchId, onStatusChange }: SearchViewProps) {
  const { search, error } = useSearch(searchId)
  const status = search?.status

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
    <div className="mx-auto max-w-5xl space-y-6 px-6 py-8">
      <header>
        <p className="text-xs uppercase tracking-wide text-muted">Search</p>
        <h2 className="font-serif text-2xl text-ink">{search.query}</h2>
      </header>
      <SearchBody search={search} />
    </div>
  )
}

function SearchBody({ search }: { search: SearchDetail }) {
  if (search.status !== 'completed') {
    return <ProgressCard search={search} />
  }
  if (search.outcome !== 'results' || !search.result_snapshot) {
    return (
      <p className="rounded-2xl border border-line bg-white p-6 text-ink">
        {search.status_note ?? 'This search finished without results.'}
      </p>
    )
  }
  return (
    <>
      {search.result_snapshot.is_stub && (
        <p className="rounded-lg bg-accent-soft px-3 py-2 text-sm text-ink">
          Placeholder data: the pipeline stages are stubs until the real ones are built.
        </p>
      )}
      <p className="text-sm text-muted">Restaurants discussed for this search, ranked by evidence-backed score.</p>
      <ResultsTable restaurants={search.result_snapshot.restaurants} />
    </>
  )
}
