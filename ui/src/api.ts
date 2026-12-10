// Typed access to the backend API. Shapes mirror backend/api_models.py.

export type SearchStatus =
  | 'queued'
  | 'running'
  | 'paused'
  | 'completed'
  | 'failed'
  | 'cancelled'

export type SearchOutcome = 'results' | 'out_of_scope' | 'not_enough_discussion'

export type ConfidenceLabel = 'high' | 'medium' | 'low' | 'insufficient'

export interface SearchSummary {
  id: string
  query: string
  status: SearchStatus
  outcome: SearchOutcome | null
  created_at: string
}

export interface StageDescription {
  key: string
  label: string
}

export interface ScoreWithConfidence {
  score: number | null
  confidence: ConfidenceLabel
}

export interface RestaurantResult {
  id: string
  rank: number
  name: string
  area: string | null
  cuisine: string | null
  headline: ScoreWithConfidence
  aspects: {
    quality: ScoreWithConfidence
    taste: ScoreWithConfidence
    value: ScoreWithConfidence
  }
  mention_count: number
  instagram_coverage: 'full' | 'partial' | 'none'
}

/** A restaurant that came up in a search stopped before scoring. */
export interface UnscoredCandidate {
  rank: number
  name: string
  area: string | null
  threads: number
  authors: number
  upvotes: number
  /** Discussed in enough threads by enough people to be frozen. */
  qualifies: boolean
}

export interface ResultSnapshot {
  restaurants: RestaurantResult[]
  /** True until the scoring stages exist: the frozen list has no scores yet. */
  unscored?: boolean
  /** Set when the search ended with not enough discussion. */
  candidates?: UnscoredCandidate[]
}

/** One restaurant of the frozen list and the discussion it was chosen by. */
export interface FrozenRestaurant {
  rank: number
  restaurant_id: string
  name: string
  area: string | null
  threads: number
  authors: number
  upvotes: number
}

/** How many of the broad pass's kept Reddit threads one query found. */
export interface QueryThreads {
  query: string
  threads: number
}

export interface SearchDetail {
  id: string
  query: string
  status: SearchStatus
  outcome: SearchOutcome | null
  stages: StageDescription[]
  stages_completed: number
  counts: Record<string, number>
  /** Searches ahead of this one; set only while it is queued. */
  queue_position: number | null
  status_note: string | null
  resume_at: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  result_snapshot: ResultSnapshot | null
  run_summary: Record<string, unknown> | null
  /** Rewordings of the question from the first stage; empty until it has run. */
  variations: string[]
  /** The question and each variation with the threads it found; empty until searched. */
  threads_per_query: QueryThreads[]
  /** The restaurants frozen for this search, most discussed first. */
  frozen_list: FrozenRestaurant[]
}

export interface ServiceUsage {
  service: string
  label: string
  usage_unit: 'requests' | 'usd' | string
  used: number
  cap: number | null
  period: 'today' | 'total'
  resets_at: string | null
}

export interface ServiceStatus {
  services: ServiceUsage[]
  model: string
  prompt_versions: Record<string, string>
}

export class ApiError extends Error {}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    throw new ApiError(await describeError(response))
  }
  return (await response.json()) as T
}

async function describeError(response: Response): Promise<string> {
  if (response.status === 422) {
    return 'Type a question about restaurants in Bengaluru (up to 200 characters).'
  }
  if (response.status === 404) {
    return 'That search no longer exists.'
  }
  if (response.status === 409) {
    return 'This search changed in the meantime. Its latest state is shown.'
  }
  return 'The app could not reach its backend. Is it running?'
}

export function createSearch(query: string): Promise<{ search_id: string; reused: boolean }> {
  return requestJson('/api/searches', {
    method: 'POST',
    body: JSON.stringify({ query }),
  })
}

export async function cancelSearch(searchId: string): Promise<SearchDetail> {
  return withListDefaults(
    await requestJson(`/api/searches/${encodeURIComponent(searchId)}/cancel`, { method: 'POST' }),
  )
}

export async function retrySearch(searchId: string): Promise<SearchDetail> {
  return withListDefaults(
    await requestJson(`/api/searches/${encodeURIComponent(searchId)}/retry`, { method: 'POST' }),
  )
}

export function runSearchAgain(searchId: string): Promise<{ search_id: string; reused: boolean }> {
  return requestJson(`/api/searches/${encodeURIComponent(searchId)}/run-again`, {
    method: 'POST',
  })
}

/** Same normalization as the backend: lowercase, trimmed, inner whitespace collapsed. */
export function normalizeQuery(query: string): string {
  return query.trim().toLowerCase().replace(/\s+/g, ' ')
}

export function listSearches(): Promise<SearchSummary[]> {
  return requestJson('/api/searches')
}

export async function getSearch(searchId: string): Promise<SearchDetail> {
  return withListDefaults(await requestJson(`/api/searches/${encodeURIComponent(searchId)}`))
}

/**
 * Fill list fields a backend from before they existed leaves out, so a UI
 * that is newer than the running backend still renders.
 */
function withListDefaults(search: SearchDetail): SearchDetail {
  return {
    ...search,
    stages: search.stages ?? [],
    variations: search.variations ?? [],
    threads_per_query: search.threads_per_query ?? [],
    frozen_list: search.frozen_list ?? [],
  }
}

export function getStatus(): Promise<ServiceStatus> {
  return requestJson('/api/status')
}

export function isActive(status: SearchStatus): boolean {
  return status === 'queued' || status === 'running' || status === 'paused'
}
