import { Component, type ErrorInfo, type ReactNode } from 'react'

interface ErrorBoundaryProps {
  children: ReactNode
}

interface ErrorBoundaryState {
  failed: boolean
}

/**
 * Shows a plain message instead of a blank page when a view fails to render.
 * Give it a `key` per view so opening another search starts it fresh.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { failed: false }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('View failed to render', error, info.componentStack)
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" className="mx-auto mt-16 max-w-xl rounded-2xl border border-line bg-white p-6">
        <h2 className="font-medium text-ink">This page could not be shown</h2>
        <p className="mt-2 text-sm text-muted">
          The search itself is safe. If you just updated the app, restart the backend so both
          halves match, then reload this page.
        </p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="mt-4 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white focus:outline-2 focus:outline-accent"
        >
          Reload
        </button>
      </div>
    )
  }
}
