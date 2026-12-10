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

export type Aspect = 'quality' | 'taste' | 'value'

export const ASPECTS: Aspect[] = ['quality', 'taste', 'value']

/** The aspects plus the overall reading: a mention's verdict on the whole place. */
export type Reading = Aspect | 'overall'

export const READINGS: Reading[] = [...ASPECTS, 'overall']

export interface ScoreWithConfidence {
  /** 0-10; null means "not enough evidence". */
  score: number | null
  confidence: ConfidenceLabel
}

/** The headline and what it is built from. */
export interface HeadlineResult extends ScoreWithConfidence {
  /** The aspects it blends, or ['overall']; empty without a headline. Absent in older snapshots. */
  basis?: Reading[]
}

/** One cited sentence of an evidence summary, or an evidence note. */
export interface SummarySentence {
  text: string
  mention_ids: string[]
}

/** What the mentions say about a restaurant with no headline, every sentence cited. */
export interface EvidenceSummary {
  sentences: SummarySentence[]
  /** Distinct authors who gave any reading of the restaurant. */
  opinion_authors: number
  model: string
  prompt_version: string
}

/**
 * Why a restaurant with a headline scored as it did, every sentence cited;
 * or, when the AI's explanation failed its checks twice, the reason it has none.
 */
export interface Explanation {
  sentences: SummarySentence[]
  omitted_reason: string | null
  /** The headline it explains. */
  headline: number
  model: string
  prompt_version: string
}

/** One aspect of a restaurant and the evidence behind its score. */
export interface AspectResult extends ScoreWithConfidence {
  /** Effective number of independent mentions. */
  n_eff: number
  n_authors: number
  positive: number
  neutral: number
  negative: number
  /** What the few opinions say, in words, when there is no score; absent in older snapshots. */
  note?: SummarySentence | null
}

export interface RestaurantResult {
  id: string
  /** Place in the ranking by score. */
  rank: number
  /** Place in the frozen list, by discussion volume. */
  frozen_rank?: number
  name: string
  area: string | null
  cuisine: string | null
  headline: HeadlineResult
  aspects: Record<Aspect, AspectResult>
  /** The overall reading's score; absent in older snapshots. */
  overall?: AspectResult
  mention_count: number
  instagram_coverage: InstagramCoverage
  /** Set only for a restaurant without a headline that has mentions. */
  summary?: EvidenceSummary | null
  /** Set only for a restaurant with a headline; absent in older snapshots. */
  explanation?: Explanation | null
}

/** What the run did, stored with the snapshot. */
export type InstagramCoverage = 'full' | 'partial' | 'none'

/** The search's one Instagram scrape, as S5 recorded it in the counts. */
export interface InstagramRun {
  actor: string
  /** The actor build that ran; null when no run happened. */
  build: string | null
  status: string | null
  /** Charged to the Apify budget before the run (its spending limit); absent in older searches. */
  charged_usd?: number | null
  /** Why Instagram was skipped or cut short; null when it finished. */
  note: string | null
}

/** Read the Instagram scrape from a search's counts, if S5 has run. */
export function instagramRun(counts: Record<string, unknown>): InstagramRun | null {
  const run = counts.instagram
  return run !== null && typeof run === 'object' && 'actor' in run ? (run as InstagramRun) : null
}

export interface RunSummary {
  restaurants_ranked: number
  restaurants_with_score: number
  restaurants_not_enough_evidence: number
  /** Absent in older snapshots. */
  restaurants_with_summary?: number
  /** Absent in older snapshots. */
  restaurants_with_explanation?: number
  explanations_omitted?: number
  restaurants_unscored: string[]
  mentions_kept: number
  mentions_scored: number
  mentions_failed: number
  prior_strength: number
  model: string
  prompt_version: string
}

/** The restaurants scored so far, while the search has no snapshot yet. */
export interface PartialResults {
  restaurants: RestaurantResult[]
  /** Frozen restaurants not scored yet, by name. */
  unscored: string[]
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
  /** Set on searches finished before scoring existed: no scores. */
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
  run_summary: RunSummary | null
  /** Until the snapshot exists: the restaurants scored so far, or null. */
  partial_results: PartialResults | null
  /** Rewordings of the question from the first stage; empty until it has run. */
  variations: string[]
  /** The question and each variation with the threads it found; empty until searched. */
  threads_per_query: QueryThreads[]
  /** The restaurants frozen for this search, most discussed first. */
  frozen_list: FrozenRestaurant[]
}

/** One mention's reading on one aspect. */
export interface MentionAspect {
  /** -1 to 1. */
  sentiment: number
  bucket: 'positive' | 'neutral' | 'negative'
  confidence: number
  /** The exact phrase of `clean_text` behind the sentiment. */
  evidence: string
  /** How much the mention counts toward this aspect's score. */
  weight: number
}

/** One post or comment judged to be about a restaurant. */
export interface Mention {
  id: string
  platform: 'reddit' | 'instagram' | string
  /** "post" or "comment" on Reddit. */
  source_type: string
  url: string
  text: string
  /** The text as scored (links removed); evidence spans are part of it. */
  clean_text: string | null
  /** The sentence naming the restaurant; always part of `text`. */
  relevant_sentence: string
  /** What a comment replies to: its thread's title and post, shortened. */
  parent_context: string | null
  upvotes: number
  posted_at: string
  /** Languages the text is written in ("en", "hi", "kn" joined by "+"); null until cleaned. */
  language: string | null
  /** Why the mention carries no weight; null while it counts. */
  exclusion_reason: string | null
  /** The AI's reading per aspect discussed and overall; empty until scored. */
  aspects: Partial<Record<Reading, MentionAspect>>
  /** Flags the AI raised: sarcasm, hedging, second_hand, comparison, promo_suspected. */
  signal_flags: string[]
  /** True when the AI could not read it after a retry. */
  signal_failed: boolean
}

/** A restaurant of one search and the mentions behind it. */
export interface RestaurantEvidence {
  restaurant_id: string
  name: string
  area: string | null
  /** This restaurant's row of the snapshot or partial results; null until scored. */
  scores: RestaurantResult | null
  mentions: Mention[]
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

export type EvaluationStatus = 'queued' | 'running' | 'paused' | 'completed' | 'failed'

/** One number of the evaluation report and the sentence explaining it. */
export interface EvaluationRow {
  group: string
  label: string
  /** null when there was not enough data to measure it. */
  value: number | null
  unit: 'correlation' | 'share' | 'tau'
  detail: string
  sentence: string
}

export interface EvaluationReport {
  model: string
  prompt_version: string
  restaurants: number
  mentions: number
  seed: number
  rows: EvaluationRow[]
}

export interface Evaluation {
  id: string
  status: EvaluationStatus
  /** Searches ahead of it; set only while it is queued. */
  queue_position: number | null
  status_note: string | null
  resume_at: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  report: EvaluationReport | null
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
    return (await readDetail(response)) ?? 'That search no longer exists.'
  }
  if (response.status === 409) {
    return 'This search changed in the meantime. Its latest state is shown.'
  }
  return 'The app could not reach its backend. Is it running?'
}

/** The backend's own plain-language `detail` message, if it sent one. */
async function readDetail(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') {
      return body.detail
    }
  } catch {
    // Not JSON: fall back to the generic message.
  }
  return null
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

/** Queue an evaluation, or get the one already waiting or running. */
export function startEvaluation(): Promise<Evaluation> {
  return requestJson('/api/evaluations', { method: 'POST' })
}

/** The most recent evaluation; null if none has ever been run. */
export function getLatestEvaluation(): Promise<Evaluation | null> {
  return requestJson('/api/evaluations/latest')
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
    partial_results: search.partial_results ?? null,
  }
}

export function getRestaurantEvidence(
  searchId: string,
  restaurantId: string,
): Promise<RestaurantEvidence> {
  return requestJson(
    `/api/searches/${encodeURIComponent(searchId)}/restaurants/${encodeURIComponent(restaurantId)}`,
  )
}

export function getStatus(): Promise<ServiceStatus> {
  return requestJson('/api/status')
}

export function isActive(status: SearchStatus): boolean {
  return status === 'queued' || status === 'running' || status === 'paused'
}
