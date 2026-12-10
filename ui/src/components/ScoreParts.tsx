import { useId, useState } from 'react'

import type { AspectResult, ConfidenceLabel, InstagramCoverage } from '../api'

const CONFIDENCE_STYLES: Record<ConfidenceLabel, string> = {
  high: 'bg-emerald-100 text-emerald-900',
  medium: 'bg-sky-100 text-sky-900',
  low: 'bg-amber-100 text-amber-900',
  insufficient: 'bg-stone-200 text-stone-700',
}

const COVERAGE_STYLES: Record<InstagramCoverage, string> = {
  full: 'bg-fuchsia-100 text-fuchsia-900',
  partial: 'bg-amber-100 text-amber-900',
  none: 'bg-stone-100 text-stone-600',
}

const COVERAGE_TITLES: Record<InstagramCoverage, string> = {
  full: 'Its Instagram hashtag was searched in full.',
  partial: 'The Instagram search stopped early, so only some posts were read.',
  none: 'No Instagram posts were read for this restaurant.',
}

/** How much Instagram evidence a restaurant has: full, partial or none. */
export function InstagramCoverageChip({ coverage }: { coverage: InstagramCoverage }) {
  return (
    <span
      title={COVERAGE_TITLES[coverage]}
      className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs ${COVERAGE_STYLES[coverage]}`}
    >
      {coverage}
    </span>
  )
}

export function ConfidenceBadge({ confidence }: { confidence: ConfidenceLabel }) {
  return (
    <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs ${CONFIDENCE_STYLES[confidence]}`}>
      {confidence === 'insufficient' ? 'not enough evidence' : confidence}
    </span>
  )
}

/** Marks a reading described in words because too few people gave it a score. */
export function TooFewToScore({ people }: { people?: string }) {
  return (
    <span
      title="Fewer than 3 independent opinions, so this is described instead of scored."
      className="mt-1 inline-block whitespace-nowrap rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-900"
    >
      {people ? `${people} · too few to score` : 'Too few to score'}
    </span>
  )
}

/**
 * A small "?" that explains a score in one sentence. It shows on hover and on
 * keyboard focus, and a click keeps it open; the text is also the button's
 * accessible description.
 */
export function HowCalculated({ text, label = 'How is this calculated?' }: { text: string; label?: string }) {
  const [pinned, setPinned] = useState(false)
  const [hovered, setHovered] = useState(false)
  const tooltipId = useId()
  const open = pinned || hovered
  return (
    <span
      className="relative inline-block align-middle"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <button
        type="button"
        aria-label={label}
        aria-describedby={tooltipId}
        aria-expanded={open}
        onClick={() => setPinned((shown) => !shown)}
        onFocus={() => setHovered(true)}
        onBlur={() => {
          setHovered(false)
          setPinned(false)
        }}
        className="ml-1 inline-flex h-4 w-4 items-center justify-center rounded-full border border-line text-[10px] leading-none text-muted hover:border-accent hover:text-ink focus:outline-2 focus:outline-accent"
      >
        ?
      </button>
      <span
        id={tooltipId}
        role="tooltip"
        className={`absolute left-1/2 top-6 z-20 w-64 -translate-x-1/2 rounded-lg border border-line bg-white p-2 text-left text-xs font-normal normal-case tracking-normal text-ink shadow-lg ${
          open ? '' : 'sr-only'
        }`}
      >
        {text}
      </span>
    </span>
  )
}

/** Positive, neutral and negative mention counts as one stacked bar. */
export function DistributionBar({ aspect }: { aspect: AspectResult }) {
  const total = aspect.positive + aspect.neutral + aspect.negative
  if (total === 0) {
    return <p className="text-xs text-muted">No mention discusses this.</p>
  }
  const parts = [
    { key: 'positive', count: aspect.positive, style: 'bg-emerald-500' },
    { key: 'neutral', count: aspect.neutral, style: 'bg-stone-300' },
    { key: 'negative', count: aspect.negative, style: 'bg-rose-500' },
  ]
  return (
    <div>
      <div
        className="flex h-2 overflow-hidden rounded-full bg-paper"
        role="img"
        aria-label={`${aspect.positive} positive, ${aspect.neutral} neutral, ${aspect.negative} negative`}
      >
        {parts.map((part) =>
          part.count > 0 ? (
            <div key={part.key} className={part.style} style={{ width: `${(part.count / total) * 100}%` }} />
          ) : null,
        )}
      </div>
      <p className="mt-1 text-xs text-muted" aria-hidden="true">
        {aspect.positive} positive · {aspect.neutral} neutral · {aspect.negative} negative
      </p>
    </div>
  )
}
