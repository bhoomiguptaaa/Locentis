import { Component } from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

/**
 * Lightweight root error boundary that catches unexpected React render/lifecycle
 * errors and renders a dark-slate recovery card instead of a blank screen.
 */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, errorInfo) {
    console.error('Locentis ErrorBoundary caught runtime error:', error, errorInfo)
  }

  handleReset = () => {
    this.setState({ error: null })
  }

  handleReload = () => {
    window.location.reload()
  }

  render() {
    const { error } = this.state
    const { children } = this.props

    if (!error) {
      return children
    }

    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 p-6 text-slate-100">
        <div
          role="alert"
          className="w-full max-w-lg rounded-2xl border border-rose-500/35 bg-slate-900/90 p-6 shadow-2xl shadow-black/60"
        >
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-rose-500/30 bg-rose-500/15 text-rose-400">
              <AlertTriangle className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1">
              <h1 className="text-base font-semibold text-slate-100">
                Locentis encountered a UI error
              </h1>
              <p className="mt-1 text-xs leading-relaxed text-slate-400">
                A component failed while rendering. You can try resetting the view
                or reloading the application.
              </p>
            </div>
          </div>

          <div className="mt-4 rounded-xl border border-slate-800 bg-slate-950/90 p-3 font-mono text-xs text-rose-300">
            {error?.message || 'Unexpected rendering error.'}
          </div>

          <div className="mt-5 flex flex-wrap gap-2.5">
            <button
              type="button"
              onClick={this.handleReset}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:from-emerald-400 hover:to-teal-400"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Recover View</span>
            </button>

            <button
              type="button"
              onClick={this.handleReload}
              className="cursor-pointer rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800"
            >
              Reload Page
            </button>
          </div>
        </div>
      </div>
    )
  }
}
