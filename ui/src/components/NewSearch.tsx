import { useState, type FormEvent } from 'react'

import { createSearch } from '../api'

const EXAMPLE_QUESTIONS = [
  'best food spots in Indiranagar',
  'best biryani in Bengaluru',
  'good cafes in Koramangala',
  'overrated restaurants in Bengaluru',
]

const MAX_QUERY_LENGTH = 200

interface NewSearchProps {
  onCreated: (searchId: string) => void
}

export function NewSearch({ onCreated }: NewSearchProps) {
  const [query, setQuery] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!query.trim() || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      const created = await createSearch(query)
      onCreated(created.search_id)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not start the search.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto flex h-full max-w-2xl flex-col justify-center px-6">
      <h2 className="text-center font-serif text-3xl text-ink">Where should you eat in Bengaluru?</h2>
      <p className="mt-2 text-center text-sm text-muted">
        Ask a question. The app reads what people say on Reddit and Instagram and scores each
        restaurant on quality, taste and value, with the evidence behind every score.
      </p>

      <form onSubmit={submit} className="mt-8">
        <label htmlFor="question" className="sr-only">
          Your question
        </label>
        <div className="flex gap-2 rounded-2xl border border-line bg-white p-2 shadow-sm focus-within:border-accent">
          <input
            id="question"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            maxLength={MAX_QUERY_LENGTH}
            placeholder="Ask about restaurants in Bengaluru"
            className="flex-1 bg-transparent px-3 py-2 text-ink outline-none placeholder:text-muted"
            autoFocus
          />
          <button
            type="submit"
            disabled={!query.trim() || submitting}
            className="rounded-xl bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
          >
            {submitting ? 'Starting…' : 'Search'}
          </button>
        </div>
        {error && (
          <p role="alert" className="mt-2 text-sm text-accent">
            {error}
          </p>
        )}
      </form>

      <div className="mt-6 flex flex-wrap justify-center gap-2" aria-label="Example questions">
        {EXAMPLE_QUESTIONS.map((example) => (
          <button
            key={example}
            type="button"
            onClick={() => setQuery(example)}
            className="rounded-full border border-line bg-paper px-3 py-1 text-sm text-muted hover:bg-white hover:text-ink"
          >
            {example}
          </button>
        ))}
      </div>
    </div>
  )
}
