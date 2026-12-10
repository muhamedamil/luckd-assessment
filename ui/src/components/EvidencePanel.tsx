import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'

import {
  type EvidenceSummary,
  type Explanation,
  type Mention,
  READINGS,
  type Reading,
  type RestaurantResult,
  type SummarySentence,
} from '../api'
import { useRestaurantEvidence } from '../hooks'
import { basisNote, describeThinEvidence, formatScore, HOW_CALCULATED } from '../results'
import { ConfidenceBadge, DistributionBar, HowCalculated } from './ScoreParts'

interface EvidencePanelProps {
  searchId: string
  restaurantId: string
  /** Shown while the evidence loads. */
  restaurantName: string
  onClose: () => void
}

const PLATFORM_LABELS: Record<string, string> = { reddit: 'Reddit', instagram: 'Instagram' }

/** Why cleaning left a mention out, in the words the panel shows. */
const EXCLUSION_LABELS: Record<string, string> = {
  deleted: 'Deleted or removed',
  bot: 'Posted by a bot',
  owner: "Restaurant's own account",
  duplicate: 'Duplicate of another mention',
  promo: 'Promo or paid post',
  uncertain_match: 'Uncertain match: may be about another place',
  not_bengaluru: 'Not in Bengaluru',
  too_short: 'Too short to hold an opinion',
  capped: 'Over the 40-mention cap',
}

const LANGUAGE_NAMES: Record<string, string> = { en: 'English', hi: 'Hindi', kn: 'Kannada' }

const READING_LABELS: Record<Reading, string> = {
  quality: 'Quality',
  taste: 'Taste',
  value: 'Value',
  overall: 'Overall verdict',
}

const FLAG_LABELS: Record<string, string> = {
  sarcasm: 'sarcasm',
  hedging: 'hedging',
  second_hand: 'second-hand',
  comparison: 'comparison',
  promo_suspected: 'possible promo',
}

const SENTIMENT_GROUPS = [
  { bucket: 'positive', label: 'Positive' },
  { bucket: 'negative', label: 'Negative' },
  { bucket: 'neutral', label: 'Neutral or mixed' },
] as const

const WEIGHT_EXPLANATION =
  'How much this mention counts toward the aspect: the AI’s confidence (less for sarcasm or ' +
  'hedging) × upvote bonus (at most 2) × 1/√n for its author’s n mentions × ½ for hearsay; ' +
  'promos count 0.'

// Characters of context shown on each side of an evidence span.
const EXCERPT_RADIUS = 160

/**
 * Right-side panel listing the mentions behind one restaurant. Focus moves to
 * its heading when it opens and Escape closes it; the caller returns focus to
 * whatever opened it.
 */
export function EvidencePanel({ searchId, restaurantId, restaurantName, onClose }: EvidencePanelProps) {
  const { evidence, error } = useRestaurantEvidence(searchId, restaurantId)
  const headingRef = useRef<HTMLHeadingElement>(null)
  // The chosen view belongs to one restaurant; another starts on "All".
  const [chosenView, setChosenView] = useState<{ restaurantId: string; view: MentionView }>({
    restaurantId,
    view: 'all',
  })
  const view = chosenView.restaurantId === restaurantId ? chosenView.view : 'all'
  const setView = (next: MentionView) => setChosenView({ restaurantId, view: next })
  const [chosenPlatform, setChosenPlatform] = useState<{
    restaurantId: string
    platform: PlatformFilter
  }>({ restaurantId, platform: 'all' })
  const platform = chosenPlatform.restaurantId === restaurantId ? chosenPlatform.platform : 'all'
  const setPlatform = (next: PlatformFilter) =>
    setChosenPlatform({ restaurantId, platform: next })

  useEffect(() => {
    headingRef.current?.focus()
  }, [restaurantId])

  // A citation shows the "All" view (the only one with mention anchors)
  // on every platform before scrolling, so the cited mention is on the page.
  const showCitedMention = (mentionId: string) => {
    flushSync(() => {
      setView('all')
      setPlatform('all')
    })
    const card = document.getElementById(`mention-${mentionId}`)
    card?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    card?.focus({ preventScroll: true })
  }

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      // Escape in a text field elsewhere (the results filter) belongs to that field.
      if (event.key === 'Escape' && !isTextFieldOutsidePanel(event.target)) onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <aside
      aria-labelledby="evidence-heading"
      className="fixed inset-y-0 right-0 z-10 flex w-full max-w-md flex-col border-l border-line bg-white shadow-xl"
    >
      <header className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <p className="text-xs uppercase tracking-wide text-muted">Evidence</p>
          <h3
            id="evidence-heading"
            ref={headingRef}
            tabIndex={-1}
            className="font-serif text-xl text-ink outline-none"
          >
            {evidence?.name ?? restaurantName}
          </h3>
          {evidence?.area && <p className="text-sm text-muted">{evidence.area}</p>}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close evidence"
          className="rounded-lg px-2 py-1 text-lg text-muted hover:bg-paper hover:text-ink focus:outline-2 focus:outline-accent"
        >
          ×
        </button>
      </header>

      <div className="flex-1 overflow-y-auto px-5 py-4" aria-live="polite">
        {error && (
          <p role="alert" className="text-sm text-accent">
            {error}
          </p>
        )}
        {!error && !evidence && <p className="text-sm text-muted">Loading mentions…</p>}
        {evidence && (
          <>
            {evidence.scores ? (
              <ScoresSection scores={evidence.scores} onCite={showCitedMention} />
            ) : (
              <p className="mb-4 text-sm text-muted">This restaurant has not been scored yet.</p>
            )}
            <MentionList
              mentions={evidence.mentions}
              view={view}
              onViewChange={setView}
              platform={platform}
              onPlatformChange={setPlatform}
            />
          </>
        )}
      </div>
    </aside>
  )
}

function ScoresSection({
  scores,
  onCite,
}: {
  scores: RestaurantResult
  onCite: (mentionId: string) => void
}) {
  const note = basisNote(scores.headline.basis)
  return (
    <section aria-label="Scores" className="mb-5 space-y-4 border-b border-line pb-5">
      <div className="flex items-baseline justify-between gap-3">
        <h4 className="text-sm font-medium text-ink">
          Overall score
          <HowCalculated text={HOW_CALCULATED.headline} label="How is the overall score calculated?" />
        </h4>
        <div className="flex items-center gap-2">
          <span className="font-serif text-2xl text-ink">{formatScore(scores.headline.score)}</span>
          <ConfidenceBadge confidence={scores.headline.confidence} />
        </div>
      </div>
      {note && <p className="-mt-3 text-right text-xs text-muted">From the {note}</p>}
      {scores.summary && <SummarySection summary={scores.summary} onCite={onCite} />}
      {scores.explanation && <ExplanationSection explanation={scores.explanation} onCite={onCite} />}
      {READINGS.map((aspect) => {
        const result = aspect === 'overall' ? scores.overall : scores.aspects[aspect]
        if (!result) return null
        return (
          <div key={aspect}>
            <div className="flex items-baseline justify-between gap-3">
              <h4 className="text-sm text-ink">
                {READING_LABELS[aspect]}
                <HowCalculated
                  text={aspect === 'overall' ? HOW_CALCULATED.overall : HOW_CALCULATED.aspect}
                  label={`How is ${READING_LABELS[aspect].toLowerCase()} calculated?`}
                />
              </h4>
              <div className="flex items-center gap-2 text-sm">
                <span className={result.score === null ? 'text-xs text-muted' : 'font-medium text-ink'}>
                  {result.score !== null
                    ? formatScore(result.score)
                    : (describeThinEvidence(result)?.lean ?? 'Not discussed')}
                </span>
                <ConfidenceBadge confidence={result.confidence} />
              </div>
            </div>
            {result.score === null && result.note && (
              <p className="mb-1 text-sm text-ink">
                <CitedText cited={result.note} onCite={onCite} />
              </p>
            )}
            <p className="mb-1 text-xs text-muted">
              n_eff {result.n_eff.toFixed(1)} from {result.n_authors}{' '}
              {result.n_authors === 1 ? 'author' : 'authors'}
              <HowCalculated text={HOW_CALCULATED.confidence} label="What do n_eff and confidence mean?" />
            </p>
            <DistributionBar aspect={result} />
          </div>
        )
      })}
    </section>
  )
}

/**
 * What the mentions say about a restaurant without a headline. Each citation
 * jumps to the mention it cites.
 */
function SummarySection({
  summary,
  onCite,
}: {
  summary: EvidenceSummary
  onCite: (mentionId: string) => void
}) {
  const people = summary.opinion_authors
  return (
    <div className="rounded-xl bg-paper p-3">
      <p className="text-xs text-muted">
        Not enough evidence for a score. What the mentions say, from {people}{' '}
        {people === 1 ? 'person' : 'people'} who gave an opinion:
      </p>
      <p className="mt-1 text-sm text-ink">
        {summary.sentences.map((sentence, index) => (
          <span key={index}>
            <CitedText cited={sentence} onCite={onCite} />{' '}
          </span>
        ))}
      </p>
      <p className="mt-1 text-[10px] text-muted">
        Written by {summary.model} with prompt {summary.prompt_version}, only from these mentions.
      </p>
    </div>
  )
}

/**
 * Why the restaurant scored as it did. Each citation jumps to the mention it
 * cites; an explanation that failed its checks is replaced by a plain note.
 */
function ExplanationSection({
  explanation,
  onCite,
}: {
  explanation: Explanation
  onCite: (mentionId: string) => void
}) {
  if (explanation.sentences.length === 0) {
    return (
      <p className="rounded-xl bg-paper p-3 text-xs text-muted">
        No explanation: the AI's answer did not cite its mentions correctly twice, so it was left
        out. The scores and mentions below are unaffected.
      </p>
    )
  }
  return (
    <div className="rounded-xl bg-paper p-3">
      <h4 className="text-xs text-muted">Why this score</h4>
      <p className="mt-1 text-sm text-ink">
        {explanation.sentences.map((sentence, index) => (
          <span key={index}>
            <CitedText cited={sentence} onCite={onCite} />{' '}
          </span>
        ))}
      </p>
      <p className="mt-1 text-[10px] text-muted">
        Written by {explanation.model} with prompt {explanation.prompt_version}, only from the
        scores and the cited mentions.
      </p>
    </div>
  )
}

/** A sentence or note followed by a link to each mention it cites. */
function CitedText({
  cited,
  onCite,
}: {
  cited: SummarySentence
  onCite: (mentionId: string) => void
}) {
  return (
    <>
      {cited.text}
      {cited.mention_ids.map((mentionId, citation) => (
        <button
          key={mentionId}
          type="button"
          onClick={() => onCite(mentionId)}
          aria-label={`Show cited mention ${citation + 1}`}
          className="ml-0.5 align-super text-[10px] text-accent underline hover:no-underline focus:outline-2 focus:outline-accent"
        >
          [{citation + 1}]
        </button>
      ))}
    </>
  )
}

type MentionView = 'all' | Reading
type PlatformFilter = 'all' | 'reddit' | 'instagram'

const PLATFORM_FILTERS: { key: PlatformFilter; label: string }[] = [
  { key: 'all', label: 'All platforms' },
  { key: 'reddit', label: 'Reddit' },
  { key: 'instagram', label: 'Instagram' },
]

function MentionList({
  mentions: allMentions,
  view,
  onViewChange: setView,
  platform,
  onPlatformChange: setPlatform,
}: {
  mentions: Mention[]
  view: MentionView
  onViewChange: (view: MentionView) => void
  platform: PlatformFilter
  onPlatformChange: (platform: PlatformFilter) => void
}) {
  const [showExcluded, setShowExcluded] = useState(false)
  if (allMentions.length === 0) {
    return (
      <p className="text-sm text-muted">
        No mentions have been collected for this restaurant yet.
      </p>
    )
  }
  const mentions =
    platform === 'all' ? allMentions : allMentions.filter((mention) => mention.platform === platform)
  const counted = mentions.filter((mention) => mention.exclusion_reason === null)
  const excluded = mentions.filter((mention) => mention.exclusion_reason !== null)
  const views: { key: MentionView; label: string; count: number }[] = [
    { key: 'all', label: 'All', count: counted.length },
    ...READINGS.map((aspect) => ({
      key: aspect,
      label: READING_LABELS[aspect],
      count: counted.filter((mention) => mention.aspects[aspect]).length,
    })),
  ]
  return (
    <>
      <div role="group" aria-label="Platform" className="mb-2 flex flex-wrap gap-1">
        {PLATFORM_FILTERS.map((option) => (
          <button
            key={option.key}
            type="button"
            aria-pressed={platform === option.key}
            onClick={() => setPlatform(option.key)}
            className={`rounded-full border px-3 py-1 text-xs focus:outline-2 focus:outline-accent ${
              platform === option.key
                ? 'border-accent bg-accent/10 text-ink'
                : 'border-line text-muted hover:text-ink'
            }`}
          >
            {option.label} (
            {option.key === 'all'
              ? allMentions.length
              : allMentions.filter((mention) => mention.platform === option.key).length}
            )
          </button>
        ))}
      </div>
      <div role="group" aria-label="Show mentions" className="mb-3 flex flex-wrap gap-1">
        {views.map((option) => (
          <button
            key={option.key}
            type="button"
            aria-pressed={view === option.key}
            onClick={() => setView(option.key)}
            className={`rounded-full border px-3 py-1 text-xs focus:outline-2 focus:outline-accent ${
              view === option.key
                ? 'border-ink bg-ink text-white'
                : 'border-line text-muted hover:text-ink'
            }`}
          >
            {option.label} ({option.count})
          </button>
        ))}
      </div>
      {view === 'all' ? (
        <>
          <p className="text-sm text-muted">
            {counted.length} {counted.length === 1 ? 'mention counts' : 'mentions count'}, most
            upvoted first.
          </p>
          <ul className="mt-3 space-y-3">
            {counted.map((mention) => (
              <MentionCard key={mention.id} mention={mention} />
            ))}
          </ul>
          {excluded.length > 0 && (
            <section className="mt-5 border-t border-line pt-4" aria-label="Excluded mentions">
              <button
                type="button"
                aria-expanded={showExcluded}
                aria-controls="excluded-mentions"
                onClick={() => setShowExcluded((shown) => !shown)}
                className="rounded-lg px-2 py-1 text-sm text-muted hover:bg-paper hover:text-ink focus:outline-2 focus:outline-accent"
              >
                {showExcluded ? 'Hide' : 'Show'} {excluded.length} excluded{' '}
                {excluded.length === 1 ? 'mention' : 'mentions'}
              </button>
              {showExcluded && (
                <ul id="excluded-mentions" className="mt-3 space-y-3">
                  {excluded.map((mention) => (
                    <MentionCard key={mention.id} mention={mention} />
                  ))}
                </ul>
              )}
            </section>
          )}
        </>
      ) : (
        <AspectMentions aspect={view} mentions={counted} />
      )}
    </>
  )
}

/** The mentions behind one aspect, grouped by sentiment, heaviest first. */
function AspectMentions({ aspect, mentions }: { aspect: Reading; mentions: Mention[] }) {
  const discussing = mentions.filter((mention) => mention.aspects[aspect])
  if (discussing.length === 0) {
    return <p className="text-sm text-muted">No counted mention gives a {READING_LABELS[aspect].toLowerCase()}.</p>
  }
  return (
    <div className="space-y-5">
      {SENTIMENT_GROUPS.map((group) => {
        const inGroup = discussing
          .filter((mention) => mention.aspects[aspect]?.bucket === group.bucket)
          .sort((a, b) => (b.aspects[aspect]?.weight ?? 0) - (a.aspects[aspect]?.weight ?? 0))
        if (inGroup.length === 0) return null
        return (
          <section key={group.bucket} aria-label={`${group.label} on ${READING_LABELS[aspect].toLowerCase()}`}>
            <h4 className="text-sm font-medium text-ink">
              {group.label} ({inGroup.length})
            </h4>
            <ul className="mt-2 space-y-3">
              {inGroup.map((mention) => (
                <MentionCard key={mention.id} mention={mention} aspect={aspect} />
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}

/**
 * One mention. With `aspect`, it shows that aspect's evidence span highlighted
 * in the scored text, with its sentiment and weight; otherwise the sentence
 * naming the restaurant, a chip per aspect read, and the full text.
 */
function MentionCard({ mention, aspect }: { mention: Mention; aspect?: Reading }) {
  const platform = PLATFORM_LABELS[mention.platform] ?? mention.platform
  const showFullText = mention.text.trim() !== mention.relevant_sentence.trim()
  const excluded = mention.exclusion_reason !== null
  const reading = aspect ? mention.aspects[aspect] : undefined
  return (
    <li
      // Only the "All" view carries the anchor, so it stays unique.
      id={aspect ? undefined : `mention-${mention.id}`}
      tabIndex={aspect ? undefined : -1}
      className={`rounded-xl border p-3 text-sm transition-colors focus:outline-2 focus:outline-accent focus:bg-accent/5 ${excluded ? 'border-dashed border-line bg-paper' : 'border-line'}`}
    >
      {mention.exclusion_reason !== null && (
        <p className="mb-2 text-xs font-medium text-ink">
          Excluded: {EXCLUSION_LABELS[mention.exclusion_reason] ?? mention.exclusion_reason}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
        <span className="rounded-full bg-paper px-2 py-0.5 text-ink">{platform}</span>
        <span>{mention.source_type}</span>
        <span aria-label={`${mention.upvotes} upvotes`}>▲ {mention.upvotes.toLocaleString()}</span>
        <span>{formatDate(mention.posted_at)}</span>
        {mention.language && <span>{formatLanguage(mention.language)}</span>}
        <a
          href={mention.url}
          target="_blank"
          rel="noreferrer"
          className="ml-auto text-accent underline hover:no-underline focus:outline-2 focus:outline-accent"
        >
          Open on {platform}
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      </div>
      {reading ? (
        <>
          <p className="mt-2 whitespace-pre-line text-ink">
            <Highlighted text={mention.clean_text ?? mention.text} span={reading.evidence} />
          </p>
          <p className="mt-2 text-xs text-muted">
            Sentiment {formatSentiment(reading.sentiment)} · AI confidence{' '}
            {Math.round(reading.confidence * 100)}% · weight {reading.weight.toFixed(2)}
            <HowCalculated text={WEIGHT_EXPLANATION} label="How is the weight calculated?" />
          </p>
        </>
      ) : (
        <>
          <p className="mt-2 text-ink">{mention.relevant_sentence}</p>
          <AspectChips mention={mention} />
        </>
      )}
      {mention.signal_flags.length > 0 && (
        <p className="mt-1 text-xs text-muted">
          Flagged: {mention.signal_flags.map((flag) => FLAG_LABELS[flag] ?? flag).join(', ')}
        </p>
      )}
      {mention.signal_failed && (
        <p className="mt-1 text-xs text-muted">The AI could not read this mention, so it counts for nothing.</p>
      )}
      {mention.parent_context && (
        <p className="mt-1 text-xs text-muted">
          In reply to: <span className="italic">{mention.parent_context}</span>
        </p>
      )}
      {!reading && showFullText && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-muted hover:text-ink focus:outline-2 focus:outline-accent">
            Full text
          </summary>
          <p className="mt-1 whitespace-pre-line text-ink">{mention.text}</p>
        </details>
      )}
    </li>
  )
}

function AspectChips({ mention }: { mention: Mention }) {
  const read = READINGS.filter((aspect) => mention.aspects[aspect])
  if (read.length === 0) return null
  return (
    <ul className="mt-2 flex flex-wrap gap-1" aria-label="Aspects this mention discusses">
      {read.map((aspect) => {
        const reading = mention.aspects[aspect]!
        return (
          <li key={aspect} className="rounded-full bg-paper px-2 py-0.5 text-xs text-ink">
            {READING_LABELS[aspect]} {formatSentiment(reading.sentiment)} · weight{' '}
            {reading.weight.toFixed(2)}
          </li>
        )
      })}
    </ul>
  )
}

/** `text` around `span` with the span marked; the whole text if it is short. */
function Highlighted({ text, span }: { text: string; span: string }) {
  const at = span ? text.indexOf(span) : -1
  if (at < 0) return <>{text}</>
  const from = Math.max(0, at - EXCERPT_RADIUS)
  const to = Math.min(text.length, at + span.length + EXCERPT_RADIUS)
  return (
    <>
      {from > 0 && '…'}
      {text.slice(from, at)}
      <mark className="rounded bg-amber-100 px-0.5 text-ink">{span}</mark>
      {text.slice(at + span.length, to)}
      {to < text.length && '…'}
    </>
  )
}

function formatSentiment(sentiment: number): string {
  return `${sentiment > 0 ? '+' : ''}${sentiment.toFixed(1)}`
}

function isTextFieldOutsidePanel(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const isTextField =
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target.isContentEditable
  return isTextField && target.closest('aside[aria-labelledby="evidence-heading"]') === null
}

function formatLanguage(language: string): string {
  return language
    .split('+')
    .map((code) => LANGUAGE_NAMES[code] ?? code)
    .join(', ')
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}
