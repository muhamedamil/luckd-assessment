import { useState } from 'react'

import { isActive } from './api'
import { NewSearch } from './components/NewSearch'
import { SearchView } from './components/SearchView'
import { Sidebar } from './components/Sidebar'
import { useSearchList, useSelectedSearchId } from './hooks'

export default function App() {
  const [selectedId, select] = useSelectedSearchId()
  const { searches, refresh, error } = useSearchList()
  // The search last reopened for an identical question, to show its age note.
  const [reusedId, setReusedId] = useState<string | null>(null)

  return (
    <div className="flex h-full">
      <Sidebar
        searches={searches}
        selectedId={selectedId}
        error={error}
        onNewSearch={() => select(null)}
        onSelect={select}
      />
      <main className="flex-1 overflow-y-auto">
        {selectedId ? (
          <SearchView
            key={selectedId}
            searchId={selectedId}
            reused={selectedId === reusedId}
            onStatusChange={refresh}
            onOpenSearch={(searchId) => {
              refresh()
              select(searchId)
            }}
          />
        ) : (
          <NewSearch
            activeSearches={searches.filter((search) => isActive(search.status))}
            onOpenSearch={select}
            onCreated={(searchId, reused) => {
              setReusedId(reused ? searchId : null)
              refresh()
              select(searchId)
            }}
          />
        )}
      </main>
    </div>
  )
}
