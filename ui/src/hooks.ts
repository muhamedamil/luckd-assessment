import { useCallback, useEffect, useState } from 'react'

import {
  getSearch,
  getStatus,
  isActive,
  listSearches,
  type SearchDetail,
  type SearchSummary,
  type ServiceStatus,
} from './api'

const POLL_INTERVAL_MS = 2000
const STATUS_POLL_INTERVAL_MS = 10000

/** The selected search id lives in the URL hash so a reload reopens it. */
export function useSelectedSearchId(): [string | null, (id: string | null) => void] {
  const read = () => {
    const match = window.location.hash.match(/^#\/search\/([\w-]+)$/)
    return match ? match[1] : null
  }
  const [searchId, setSearchId] = useState<string | null>(read)

  useEffect(() => {
    const onHashChange = () => setSearchId(read())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  const select = useCallback((id: string | null) => {
    window.location.hash = id ? `/search/${id}` : '/'
  }, [])

  return [searchId, select]
}

/** Sidebar list; keeps polling while any search is still in progress. */
export function useSearchList(): { searches: SearchSummary[]; refresh: () => void; error: string | null } {
  const [searches, setSearches] = useState<SearchSummary[]>([])
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    const load = async () => {
      try {
        const latest = await listSearches()
        if (cancelled) return
        setSearches(latest)
        setError(null)
        if (latest.some((search) => isActive(search.status))) {
          timer = window.setTimeout(load, POLL_INTERVAL_MS)
        }
      } catch (caught) {
        if (cancelled) return
        setError(caught instanceof Error ? caught.message : 'Could not load searches.')
        timer = window.setTimeout(load, POLL_INTERVAL_MS * 2)
      }
    }
    void load()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [version])

  const refresh = useCallback(() => setVersion((value) => value + 1), [])
  return { searches, refresh, error }
}

/** One search; polls every 2 seconds while it is queued, running or paused. */
export function useSearch(searchId: string): {
  search: SearchDetail | null
  error: string | null
  reload: () => void
} {
  const [search, setSearch] = useState<SearchDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    const load = async () => {
      try {
        const latest = await getSearch(searchId)
        if (cancelled) return
        setSearch(latest)
        setError(null)
        if (isActive(latest.status)) {
          timer = window.setTimeout(load, POLL_INTERVAL_MS)
        }
      } catch (caught) {
        if (cancelled) return
        setError(caught instanceof Error ? caught.message : 'Could not load this search.')
        timer = window.setTimeout(load, POLL_INTERVAL_MS * 2)
      }
    }
    void load()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [searchId, version])

  const reload = useCallback(() => setVersion((value) => value + 1), [])
  return { search, error, reload }
}

/** Current time that ticks every second, for elapsed-time displays. */
export function useNow(enabled: boolean): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!enabled) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [enabled])
  return now
}

/** Service usage for the sidebar footer, refreshed every 10 seconds. */
export function useServiceStatus(): ServiceStatus | null {
  const [status, setStatus] = useState<ServiceStatus | null>(null)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const latest = await getStatus()
        if (!cancelled) setStatus(latest)
      } catch {
        // The sidebar already reports an unreachable backend; keep the last value.
      }
    }
    void load()
    const timer = window.setInterval(load, STATUS_POLL_INTERVAL_MS)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [])

  return status
}
