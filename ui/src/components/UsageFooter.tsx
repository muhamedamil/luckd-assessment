import type { ServiceUsage } from '../api'
import { useServiceStatus } from '../hooks'

export function UsageFooter() {
  const status = useServiceStatus()

  return (
    <footer className="border-t border-line p-4 text-xs text-muted" aria-label="Service usage">
      <p>Runs locally on free API tiers.</p>
      {status && (
        <>
          <dl className="mt-2 space-y-1">
            {status.services.map((usage) => (
              <div key={usage.service} className="flex justify-between gap-2">
                <dt>{usage.label}</dt>
                <dd className="text-ink">{formatUsage(usage)}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2">
            Model <span className="text-ink">{status.model}</span>
            {Object.keys(status.prompt_versions).length > 0 && (
              <>
                {' · prompts '}
                {Object.entries(status.prompt_versions)
                  .map(([name, version]) => `${name} ${version}`)
                  .join(', ')}
              </>
            )}
          </p>
        </>
      )}
    </footer>
  )
}

function formatUsage(usage: ServiceUsage): string {
  const amount = (value: number) =>
    usage.usage_unit === 'usd' ? `$${value.toFixed(2)}` : value.toLocaleString()
  const period = usage.period === 'total' ? 'total' : 'today'
  if (usage.cap === null) return `${amount(usage.used)} ${period}`
  return `${amount(usage.used)} / ${amount(usage.cap)} ${period}`
}
