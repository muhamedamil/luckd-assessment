import { NewSearch } from './components/NewSearch'
import { SearchView } from './components/SearchView'
import { Sidebar } from './components/Sidebar'
import { useSearchList, useSelectedSearchId } from './hooks'

export default function App() {
  const [selectedId, select] = useSelectedSearchId()
  const { searches, refresh, error } = useSearchList()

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
          <SearchView key={selectedId} searchId={selectedId} onStatusChange={refresh} />
        ) : (
          <NewSearch
            onCreated={(searchId) => {
              refresh()
              select(searchId)
            }}
          />
        )}
      </main>
    </div>
  )
}
