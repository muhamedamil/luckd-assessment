import { useEffect, useRef, useState } from 'react'

import type { Mention } from '../api'
import { useRestaurantEvidence } from '../hooks'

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

/**
 * Right-side panel listing the mentions behind one restaurant. Focus moves to
 * its heading when it opens and Escape closes it; the caller returns focus to
 * whatever opened it.
 */
export function EvidencePanel({ searchId, restaurantId, restaurantName, onClose }: EvidencePanelProps) {
  const { evidence, error } = useRestaurantEvidence(searchId, restaurantId)
  const headingRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    headingRef.current?.focus()
  }, [restaurantId])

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
        {evidence && <MentionList mentions={evidence.mentions} />}
      </div>
    </aside>
  )
}

function MentionList({ mentions }: { mentions: Mention[] }) {
  const [showExcluded, setShowExcluded] = useState(false)
  if (mentions.length === 0) {
    return (
      <p className="text-sm text-muted">
        No mentions have been collected for this restaurant yet.
      </p>
    )
  }
  const counted = mentions.filter((mention) => mention.exclusion_reason === null)
  const excluded = mentions.filter((mention) => mention.exclusion_reason !== null)
  return (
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
  )
}

function MentionCard({ mention }: { mention: Mention }) {
  const platform = PLATFORM_LABELS[mention.platform] ?? mention.platform
  const showFullText = mention.text.trim() !== mention.relevant_sentence.trim()
  const excluded = mention.exclusion_reason !== null
  return (
    <li
      id={`mention-${mention.id}`}
      className={`rounded-xl border p-3 text-sm ${excluded ? 'border-dashed border-line bg-paper' : 'border-line'}`}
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
      <p className="mt-2 text-ink">{mention.relevant_sentence}</p>
      {mention.parent_context && (
        <p className="mt-1 text-xs text-muted">
          In reply to: <span className="italic">{mention.parent_context}</span>
        </p>
      )}
      {showFullText && (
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
