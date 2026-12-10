import { type Evaluation, type EvaluationRow, isActive } from '../api'
import { useLatestEvaluation } from '../hooks'

const STATUS_TEXT: Record<Evaluation['status'], string> = {
  queued: 'Waiting for its turn in the queue.',
  running: 'Running the checks…',
  paused: 'Paused.',
  completed: 'Finished.',
  failed: 'Stopped.',
}

/** The "Run evaluation" page: start an evaluation and read the latest report. */
export function EvaluationView() {
  const { evaluation, error, start } = useLatestEvaluation()
  const active = evaluation ? isActive(evaluation.status) : false

  return (
    <div className="mx-auto max-w-4xl px-8 py-10">
      <h2 className="font-serif text-2xl text-ink">How reliable are the scores?</h2>
      <p className="mt-2 text-sm text-muted">
        Three automated checks over every restaurant scored so far: whether two random halves of
        a restaurant's mentions agree, whether the AI reads the same mentions the same way twice,
        and whether the ranking survives small changes to the evidence. There is no hand-labelled
        ground truth, so these measure consistency, not accuracy.
      </p>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void start()}
          disabled={active || evaluation === undefined}
          className="rounded-lg bg-ink px-4 py-2 text-sm font-medium text-white hover:bg-ink/90 focus:outline-2 focus:outline-accent disabled:cursor-not-allowed disabled:opacity-50"
        >
          {active ? 'Evaluation in progress' : 'Run evaluation'}
        </button>
        <span className="text-xs text-muted">
          Uses about 2 AI calls; it waits its turn behind any running search.
        </span>
      </div>

      {error && <p className="mt-4 text-sm text-accent">{error}</p>}
      {evaluation === null && (
        <p className="mt-6 text-sm text-muted">No evaluation has been run yet.</p>
      )}
      {evaluation && <EvaluationStatusLine evaluation={evaluation} />}
      {evaluation?.report && <Report evaluation={evaluation} />}
    </div>
  )
}

function EvaluationStatusLine({ evaluation }: { evaluation: Evaluation }) {
  if (evaluation.status === 'completed') return null
  return (
    <p role="status" className="mt-6 rounded-lg border border-line bg-paper px-4 py-3 text-sm">
      {STATUS_TEXT[evaluation.status]}
      {evaluation.status === 'queued' && evaluation.queue_position !== null && (
        <>
          {' '}
          {evaluation.queue_position} {evaluation.queue_position === 1 ? 'search' : 'searches'}{' '}
          ahead.
        </>
      )}
      {evaluation.status_note && <> {evaluation.status_note}</>}
      {evaluation.status === 'paused' && evaluation.resume_at && (
        <> It resumes at {new Date(evaluation.resume_at).toLocaleTimeString()}.</>
      )}
    </p>
  )
}

function Report({ evaluation }: { evaluation: Evaluation }) {
  const report = evaluation.report
  if (!report) return null
  const groups = [...new Set(report.rows.map((row) => row.group))]
  return (
    <section className="mt-8" aria-label="Evaluation report">
      <p className="text-sm text-muted">
        {report.restaurants} restaurants and {report.mentions} scored mentions · read by{' '}
        {report.model} with prompt {report.prompt_version} · seed {report.seed}
        {evaluation.finished_at && <> · {new Date(evaluation.finished_at).toLocaleString()}</>}
      </p>
      <table className="mt-4 w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-muted">
            <th scope="col" className="py-2 pr-4 font-medium">
              Check
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Result
            </th>
            <th scope="col" className="py-2 font-medium">
              What it means
            </th>
          </tr>
        </thead>
        {groups.map((group) => (
          <tbody key={group}>
            <tr>
              <th scope="rowgroup" colSpan={3} className="pt-5 pb-1 text-left font-serif text-base text-ink">
                {group}
              </th>
            </tr>
            {report.rows
              .filter((row) => row.group === group)
              .map((row) => (
                <ReportRow key={`${row.group}-${row.label}`} row={row} />
              ))}
          </tbody>
        ))}
      </table>
    </section>
  )
}

function ReportRow({ row }: { row: EvaluationRow }) {
  return (
    <tr className="border-b border-line align-top last:border-0">
      <th scope="row" className="py-2 pr-4 text-left font-normal">
        <span className="text-ink">{row.label}</span>
        <span className="mt-0.5 block text-xs text-muted">{row.detail}</span>
      </th>
      <td className="whitespace-nowrap py-2 pr-4 font-semibold text-ink">{formatValue(row)}</td>
      <td className="py-2 text-muted">{row.sentence}</td>
    </tr>
  )
}

function formatValue(row: EvaluationRow): string {
  if (row.value === null) return 'n/a'
  if (row.unit === 'share') return `${Math.round(row.value * 100)}%`
  return row.value.toFixed(2)
}
