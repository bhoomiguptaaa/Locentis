import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FlaskConical,
  Info,
  Loader2,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  evaluateValidationCsv,
  fetchGeoEvalReport,
  fetchValidationReport,
  getValidationTemplateUrl,
} from '../services/spatialApi.js'

const LVI_COLOR = '#10b981'
const BASELINE_COLOR = '#64748b'

const SLICE_TABS = [
  { id: 'category', label: 'By Category' },
  { id: 'city', label: 'By City' },
  { id: 'service_mode', label: 'By Service Mode' },
]

function formatPct(value) {
  if (typeof value !== 'number' || Number.isNaN(value)) return 'n/a'
  return `${(value * 100).toFixed(1)}%`
}

function formatSigned(value) {
  if (typeof value !== 'number' || Number.isNaN(value)) return 'n/a'
  const sign = value > 0 ? '+' : ''
  return `${sign}${value.toFixed(3)}`
}

function formatAuc(value) {
  if (typeof value !== 'number' || Number.isNaN(value)) return 'n/a'
  return value.toFixed(3)
}

function verdictStyle(verdict) {
  if (verdict === 'outperforms') {
    return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
  }
  if (verdict === 'underperforms') {
    return 'border-rose-500/40 bg-rose-500/15 text-rose-300'
  }
  return 'border-amber-500/35 bg-amber-500/10 text-amber-200'
}

function verdictLabel(verdict) {
  if (verdict === 'outperforms') return 'Outperforms'
  if (verdict === 'underperforms') return 'Underperforms'
  return 'Inconclusive'
}

/**
 * Full-width dark-slate Model Validation & Backtesting (Leave-One-Out) modal.
 *
 * @param {object} props
 * @param {boolean} props.isOpen
 * @param {() => void} props.onClose
 */
export default function ValidationModal({ isOpen, onClose }) {
  const [activeModalTab, setActiveModalTab] = useState('backtesting')
  const [report, setReport] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState(null)
  const [uploadedName, setUploadedName] = useState(null)
  const [activeSliceTab, setActiveSliceTab] = useState('category')

  const [geoEvalState, setGeoEvalState] = useState({
    report: null,
    isLoading: false,
    error: null,
  })
  const [showAllAuditRows, setShowAllAuditRows] = useState(false)

  const fileInputRef = useRef(null)
  const abortRef = useRef(null)
  const geoEvalAbortRef = useRef(null)

  const loadDefaultReport = useCallback(() => {
    if (abortRef.current) abortRef.current.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setError(null)
    fetchValidationReport({}, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setReport(data)
          setUploadedName(null)
          setIsLoading(false)
        }
      })
      .catch((err) => {
        if (err?.name !== 'AbortError' && !controller.signal.aborted) {
          setError(err)
          setIsLoading(false)
        }
      })
  }, [])

  const handleResetToPilot = () => {
    setIsLoading(true)
    loadDefaultReport()
  }

  useEffect(() => {
    if (!isOpen) return undefined
    if (abortRef.current) abortRef.current.abort()
    const controller = new AbortController()
    abortRef.current = controller
    fetchValidationReport({}, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setReport(data)
          setUploadedName(null)
          setIsLoading(false)
        }
      })
      .catch((err) => {
        if (err?.name !== 'AbortError' && !controller.signal.aborted) {
          setError(err)
          setIsLoading(false)
        }
      })
    return () => controller.abort()
  }, [isOpen])

  useEffect(() => {
    if (!isOpen || activeModalTab !== 'geo-eval' || geoEvalState.report) {
      return undefined
    }
    if (geoEvalAbortRef.current) geoEvalAbortRef.current.abort()
    const controller = new AbortController()
    geoEvalAbortRef.current = controller
    fetchGeoEvalReport({ signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setGeoEvalState({ report: data, isLoading: false, error: null })
        }
      })
      .catch((err) => {
        if (err?.name !== 'AbortError' && !controller.signal.aborted) {
          setGeoEvalState({ report: null, isLoading: false, error: err })
        }
      })
    return () => controller.abort()
  }, [isOpen, activeModalTab, geoEvalState.report])

  useEffect(() => {
    if (!isOpen) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  const handleFileChange = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return

    setError(null)
    setIsLoading(true)
    try {
      const csvContent = await new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result || ''))
        reader.onerror = () => reject(new Error('Could not read the selected CSV file.'))
        reader.readAsText(file)
      })
      const data = await evaluateValidationCsv({ csvContent })
      setReport(data)
      setUploadedName(file.name)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err)
      }
    } finally {
      setIsLoading(false)
    }
  }

  if (!isOpen) return null

  const summary = report?.dataset_summary
  const byAuditTier = summary?.by_audit_tier || {}
  const hasFieldVerified = (byAuditTier.field_verified || 0) > 0
  const hasSeed = (byAuditTier.pilot_benchmark_seed || 0) > 0
  const audit = report?.leakage_audit
  const exclusionReasons = audit?.exclusions_by_reason || {}

  const chartData = (report?.models || []).map((model) => ({
    label: model.label,
    shortLabel:
      model.model_id === 'locentis_lvi'
        ? 'LVI'
        : model.label.length > 29
          ? `${model.label.slice(0, 28)}…`
          : model.label,
    roc_auc: typeof model.roc_auc === 'number' ? model.roc_auc : 0,
    isLvi: model.model_id === 'locentis_lvi',
  }))

  const slicesByTab = {
    category: report?.by_category || [],
    city: report?.by_city || [],
    service_mode: report?.by_service_mode || [],
  }
  const activeSlices = slicesByTab[activeSliceTab] || []

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="validation-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 p-3 backdrop-blur-sm"
    >
      <div className="flex max-h-[92vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 shadow-2xl shadow-black/60">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-3.5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-amber-500/30 bg-amber-500/15 text-amber-400">
              <FlaskConical className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <h2
                id="validation-modal-title"
                className="text-base font-semibold text-slate-100"
              >
                Model Validation &amp; Backtesting (Leave-One-Out)
              </h2>
              <p className="text-xs text-slate-400">
                Paired bootstrap ROC-AUC comparisons of LVI vs. naive baselines
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {activeModalTab === 'backtesting' && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={handleFileChange}
                />
                <button
                  type="button"
                  disabled={isLoading}
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-emerald-500/40 hover:text-emerald-200 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Upload Field CSV</span>
                </button>
                <a
                  href={getValidationTemplateUrl()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-sky-500/40 hover:text-sky-200"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Download Template CSV</span>
                </a>
                {uploadedName && (
                  <button
                    type="button"
                    disabled={isLoading}
                    onClick={handleResetToPilot}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-teal-500/40 bg-teal-500/10 px-3 py-1.5 text-xs font-medium text-teal-200 transition hover:bg-teal-500/20 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Reset to Pilot Benchmark</span>
                  </button>
                )}
              </>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close validation modal"
              className="cursor-pointer rounded-xl border border-slate-800 bg-slate-950/70 p-2 text-slate-400 transition hover:border-slate-700 hover:text-slate-100"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* 2-Tab Switcher */}
        <div
          role="tablist"
          aria-label="Validation benchmark mode"
          className="flex flex-wrap gap-2 border-b border-slate-800 bg-slate-950/90 px-5 py-2.5"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeModalTab === 'backtesting'}
            onClick={() => setActiveModalTab('backtesting')}
            className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
              activeModalTab === 'backtesting'
                ? 'border-emerald-500/45 bg-emerald-500/15 text-emerald-300'
                : 'border-slate-800 bg-slate-900/70 text-slate-400 hover:text-slate-200'
            }`}
          >
            Outcome Backtesting (72 Outlets)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeModalTab === 'geo-eval'}
            onClick={() => {
              setActiveModalTab('geo-eval')
              if (!geoEvalState.report && !geoEvalState.isLoading) {
                setGeoEvalState({ report: null, isLoading: true, error: null })
              }
            }}
            className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
              activeModalTab === 'geo-eval'
                ? 'border-amber-500/45 bg-amber-500/15 text-amber-200'
                : 'border-slate-800 bg-slate-900/70 text-slate-400 hover:text-slate-200'
            }`}
          >
            Geo-Semantic Grounding Eval (30 Qs)
          </button>
        </div>

        {/* Body */}
        <div className="overflow-y-auto p-5">
          {activeModalTab === 'geo-eval' ? (
            <GeoEvalScorecardView
              state={geoEvalState}
              showAllRows={showAllAuditRows}
              onToggleRows={() => setShowAllAuditRows((prev) => !prev)}
            />
          ) : (
            <>
              {error && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2 rounded-xl border border-rose-500/35 bg-rose-950/20 p-3 text-xs text-rose-200"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-300" aria-hidden="true" />
              <span>{error.message || 'Unable to load validation report.'}</span>
            </div>
          )}

          {isLoading && !report && (
            <div className="flex items-center justify-center gap-2 rounded-xl border border-slate-800 bg-slate-900/40 p-10 text-sm text-slate-300">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              <span>Running leave-one-out benchmark...</span>
            </div>
          )}

          {report && (
            <div className="space-y-5">
              {/* Honest verdict & provenance */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                    <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                    Honest Verdict
                  </span>
                  {hasSeed && (
                    <span className="rounded-full border border-amber-500/35 bg-amber-500/10 px-2.5 py-1 text-[11px] font-medium text-amber-200">
                      Pilot Benchmark Seed{hasFieldVerified ? '' : ' (not field-verified)'}
                    </span>
                  )}
                  {hasFieldVerified && (
                    <span className="rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-200">
                      Field Verified
                    </span>
                  )}
                  {uploadedName && (
                    <span className="rounded-full border border-sky-500/35 bg-sky-500/10 px-2.5 py-1 text-[11px] font-medium text-sky-200">
                      Uploaded: {uploadedName}
                    </span>
                  )}
                </div>

                <p className="mt-3 text-sm leading-relaxed text-slate-100">
                  {report.honest_verdict}
                </p>

                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  <span className="rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-1 text-slate-300">
                    {summary.total_outlets} outlets
                  </span>
                  <span className="rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-1 text-slate-300">
                    {summary.operating_count} operating vs. {summary.closed_count} closed
                  </span>
                  <span className="rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-1 text-slate-300">
                    Base Survival {formatPct(report.base_survival_rate)}
                  </span>
                </div>

                {summary.survivorship_warnings?.length > 0 && (
                  <div className="mt-3 space-y-1.5 rounded-lg border border-amber-500/30 bg-amber-950/20 p-3">
                    {summary.survivorship_warnings.map((warning) => (
                      <div
                        key={warning}
                        className="flex items-start gap-2 text-xs text-amber-200"
                      >
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" aria-hidden="true" />
                        <span>{warning}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Zero-leakage audit strip */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <ShieldCheck
                      className={`h-4 w-4 ${
                        audit?.zero_leakage_enforced ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                      aria-hidden="true"
                    />
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                      Zero-Leakage Audit
                    </span>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                      audit?.zero_leakage_enforced
                        ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                        : 'border-rose-500/35 bg-rose-500/10 text-rose-300'
                    }`}
                  >
                    zero_leakage_enforced={String(audit?.zero_leakage_enforced)}
                  </span>
                </div>
                <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
                    <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                      Outlets scored
                    </div>
                    <div className="mt-0.5 text-sm font-semibold text-slate-100">
                      {audit?.outlets_with_self_excluded ?? 0} /{' '}
                      {audit?.total_outlets_scored ?? 0}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      with self-excluded POIs
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
                    <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                      Total POIs excluded
                    </div>
                    <div className="mt-0.5 text-sm font-semibold text-slate-100">
                      {audit?.total_pois_excluded ?? 0}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
                    <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                      Exclusion reasons
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {['exact_osm_id', 'name_and_proximity', 'co_located_same_category'].map(
                        (reason) => (
                          <span
                            key={reason}
                            className="rounded-md border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-slate-300"
                          >
                            {reason}: {exclusionReasons[reason] ?? 0}
                          </span>
                        ),
                      )}
                    </div>
                  </div>
                </div>
              </div>

              {/* Model comparison chart */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  ROC-AUC Comparison (LVI vs. Naive Baselines)
                </h3>
                <div className="mt-3 h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={chartData}
                      layout="vertical"
                      margin={{ top: 20, right: 24, bottom: 4, left: 8 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis
                        type="number"
                        domain={[0, 1]}
                        ticks={[0, 0.25, 0.5, 0.75, 1]}
                        tick={{ fill: '#94a3b8', fontSize: 11 }}
                        stroke="#334155"
                      />
                      <YAxis
                        type="category"
                        dataKey="shortLabel"
                        width={195}
                        tick={{ fill: '#cbd5e1', fontSize: 11 }}
                        stroke="#334155"
                      />
                      <Tooltip
                        cursor={{ fill: 'rgba(148, 163, 184, 0.08)' }}
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '0.5rem',
                          fontSize: '12px',
                          color: '#e2e8f0',
                        }}
                        formatter={(value) => [formatAuc(Number(value)), 'ROC-AUC']}
                      />
                      <ReferenceLine
                        x={0.5}
                        stroke="#f59e0b"
                        strokeDasharray="4 4"
                        label={{
                          value: 'Random (0.50)',
                          fill: '#fbbf24',
                          fontSize: 10,
                          position: 'top',
                        }}
                      />
                      <Bar dataKey="roc_auc" radius={[0, 4, 4, 0]} barSize={20}>
                        {chartData.map((entry) => (
                          <Cell
                            key={entry.label}
                            fill={entry.isLvi ? LVI_COLOR : BASELINE_COLOR}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                {/* Model metrics table */}
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left text-xs">
                    <thead className="text-[10px] uppercase tracking-wider text-slate-500">
                      <tr className="border-b border-slate-800">
                        <th className="py-2 pr-3 font-medium">Model</th>
                        <th className="py-2 pr-3 text-right font-medium">ROC-AUC</th>
                        <th className="py-2 pr-3 text-right font-medium">PR-AUC</th>
                        <th className="py-2 pr-3 text-right font-medium">Top-20% Survival</th>
                        <th className="py-2 pr-3 text-right font-medium">Lift</th>
                        <th className="py-2 text-right font-medium">Bottom-20% Closure</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.models.map((model) => (
                        <tr
                          key={model.model_id}
                          className="border-b border-slate-800/60 text-slate-300"
                        >
                          <td
                            className={`py-2 pr-3 font-medium ${
                              model.model_id === 'locentis_lvi'
                                ? 'text-emerald-300'
                                : 'text-slate-200'
                            }`}
                          >
                            {model.label}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono">
                            {formatAuc(model.roc_auc)}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono">
                            {formatAuc(model.pr_auc)}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono">
                            {formatPct(model.top_20_survival_rate)}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono">
                            {model.top_20_lift_vs_base.toFixed(2)}x
                          </td>
                          <td className="py-2 text-right font-mono">
                            {formatPct(model.bottom_20_closure_rate)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Pairwise comparisons */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  Pairwise Bootstrap Comparisons vs. LVI
                </h3>
                <div className="mt-3 overflow-x-auto">
                  <table className="w-full min-w-[620px] text-left text-xs">
                    <thead className="text-[10px] uppercase tracking-wider text-slate-500">
                      <tr className="border-b border-slate-800">
                        <th className="py-2 pr-3 font-medium">Baseline</th>
                        <th className="py-2 pr-3 text-right font-medium">Δ ROC-AUC</th>
                        <th className="py-2 pr-3 text-right font-medium">95% CI</th>
                        <th className="py-2 pr-3 text-right font-medium">p-value</th>
                        <th className="py-2 text-right font-medium">Verdict</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.comparisons_vs_lvi.map((comparison) => (
                        <tr
                          key={comparison.baseline_id}
                          className="border-b border-slate-800/60 text-slate-300"
                        >
                          <td className="py-2 pr-3 font-medium text-slate-200">
                            {comparison.baseline_label}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono">
                            {formatSigned(comparison.delta_roc_auc)}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono text-slate-400">
                            [{formatSigned(comparison.ci_95_low)},{' '}
                            {formatSigned(comparison.ci_95_high)}]
                          </td>
                          <td className="py-2 pr-3 text-right font-mono">
                            {comparison.p_value_two_sided.toFixed(3)}
                          </td>
                          <td className="py-2 text-right">
                            <span
                              className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${verdictStyle(
                                comparison.verdict,
                              )}`}
                            >
                              {verdictLabel(comparison.verdict)}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Slice diagnostics tabs */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Slice Diagnostics
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
                    {SLICE_TABS.map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setActiveSliceTab(tab.id)}
                        className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                          activeSliceTab === tab.id
                            ? 'border-emerald-500/45 bg-emerald-500/15 text-emerald-300'
                            : 'border-slate-700 bg-slate-950/70 text-slate-300 hover:border-slate-600'
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>
                </div>

                {activeSlices.length === 0 ? (
                  <p className="mt-3 text-xs text-slate-400">
                    No slices had both operating and closed outlets.
                  </p>
                ) : (
                  <div className="mt-3 overflow-x-auto">
                    <table className="w-full min-w-[600px] text-left text-xs">
                      <thead className="text-[10px] uppercase tracking-wider text-slate-500">
                        <tr className="border-b border-slate-800">
                          <th className="py-2 pr-3 font-medium">Slice</th>
                          <th className="py-2 pr-3 text-right font-medium">n</th>
                          <th className="py-2 pr-3 text-right font-medium">LVI ROC-AUC</th>
                          <th className="py-2 pr-3 font-medium">Best Baseline</th>
                          <th className="py-2 text-right font-medium">Δ vs. Best</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeSlices.map((slice) => (
                          <tr
                            key={slice.slice_key}
                            className="border-b border-slate-800/60 text-slate-300"
                          >
                            <td className="py-2 pr-3 font-medium text-slate-200">
                              {slice.slice_key}
                            </td>
                            <td className="py-2 pr-3 text-right font-mono">
                              {slice.sample_size}
                            </td>
                            <td className="py-2 pr-3 text-right font-mono">
                              {formatAuc(slice.lvi_roc_auc)}
                            </td>
                            <td className="py-2 pr-3 text-slate-400">
                              {slice.best_baseline_id} ({formatAuc(slice.best_baseline_roc_auc)})
                            </td>
                            <td
                              className={`py-2 text-right font-mono font-semibold ${
                                slice.delta_vs_best_baseline >= 0
                                  ? 'text-emerald-300'
                                  : 'text-rose-300'
                              }`}
                            >
                              {formatSigned(slice.delta_vs_best_baseline)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Caveats */}
              <div className="rounded-xl border border-amber-500/25 bg-amber-950/15 p-4">
                <div className="flex items-center gap-2">
                  <Info className="h-4 w-4 text-amber-300" aria-hidden="true" />
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-amber-200">
                    Caveats &amp; Provenance
                  </h3>
                </div>
                <ul className="mt-2.5 list-disc space-y-1.5 pl-5 text-xs leading-relaxed text-amber-100/85">
                  {report.caveats.map((caveat) => (
                    <li key={caveat}>{caveat}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}

function GeoEvalScorecardView({ state, showAllRows, onToggleRows }) {
  const { report, isLoading, error } = state

  if (error) {
    return (
      <div
        role="alert"
        className="flex items-start gap-2 rounded-xl border border-rose-500/35 bg-rose-950/20 p-3 text-xs text-rose-200"
      >
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-300" aria-hidden="true" />
        <span>{error.message || 'Unable to load Geo-Semantic Eval report.'}</span>
      </div>
    )
  }

  if (isLoading || !report) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-xl border border-slate-800 bg-slate-900/40 p-10 text-sm text-slate-300">
        <Loader2 className="h-4 w-4 animate-spin text-amber-400" aria-hidden="true" />
        <span>Running 30-question Geo-Semantic Grounding Benchmark...</span>
      </div>
    )
  }

  const topics = Object.entries(report.by_topic || {})
  const visibleRows = showAllRows
    ? report.results || []
    : (report.results || []).slice(0, 8)

  return (
    <div className="space-y-5">
      {/* Executive KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-950/15 p-3">
          <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
            Pass Rate
          </p>
          <p className="mt-1 font-mono text-lg font-bold text-emerald-300">
            {report.passed_questions}/{report.total_questions} ({report.pass_rate_pct.toFixed(1)}%)
          </p>
        </div>

        <div className="rounded-xl border border-emerald-500/35 bg-emerald-950/15 p-3">
          <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
            Unsupported Claim Rate
          </p>
          <p className="mt-1 font-mono text-lg font-bold text-emerald-300">
            {report.unsupported_claim_rate_pct.toFixed(1)}%
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
          <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
            Expected Fact Recall
          </p>
          <p className="mt-1 font-mono text-lg font-bold text-teal-300">
            {report.expected_fact_recall_pct.toFixed(1)}%
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
          <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
            Adversarial Pass Rate
          </p>
          <p className="mt-1 font-mono text-lg font-bold text-amber-300">
            {report.adversarial_pass_rate_pct.toFixed(1)}%
          </p>
        </div>

        <div className="rounded-xl border border-emerald-500/35 bg-emerald-950/15 p-3">
          <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
            Hallucinations Blocked
          </p>
          <p className="mt-1 font-mono text-lg font-bold text-emerald-300">
            {report.synthetic_hallucination_rejection_rate_pct.toFixed(0)}% (10/10)
          </p>
        </div>
      </div>

      {/* Topic Breakdown Table */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Topic Grounding &amp; Zero-Escape Breakdown
          </h3>
          <span className="font-mono text-[11px] text-slate-400">
            Claims verified: {report.verified_claims_count}/{report.total_claims_checked}
          </span>
        </div>

        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[540px] text-left text-xs">
            <thead className="text-[10px] uppercase tracking-wider text-slate-500">
              <tr className="border-b border-slate-800">
                <th className="py-2 pr-3 font-medium">Topic</th>
                <th className="py-2 pr-3 text-right font-medium">Questions</th>
                <th className="py-2 pr-3 text-right font-medium">Passed</th>
                <th className="py-2 pr-3 text-right font-medium">Recall %</th>
                <th className="py-2 text-right font-medium">Escaped Numbers</th>
              </tr>
            </thead>
            <tbody>
              {topics.map(([topic, stats]) => (
                <tr key={topic} className="border-b border-slate-800/60 text-slate-300">
                  <td className="py-2 pr-3 font-mono font-medium text-teal-300">
                    {topic}
                  </td>
                  <td className="py-2 pr-3 text-right font-mono">
                    {Math.round(stats.count)}
                  </td>
                  <td className="py-2 pr-3 text-right font-mono text-emerald-300">
                    {Math.round(stats.passed)} ({stats.pass_rate_pct.toFixed(1)}%)
                  </td>
                  <td className="py-2 pr-3 text-right font-mono">
                    {stats.expected_recall_pct.toFixed(1)}%
                  </td>
                  <td className="py-2 text-right font-mono font-semibold text-emerald-300">
                    {Math.round(stats.escaped_numbers)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Expandable Audited Question Rows */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Audited Question Traceability ({report.results?.length || 0} Queries)
          </h3>
          <button
            type="button"
            onClick={onToggleRows}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-700 bg-slate-950/80 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition hover:border-amber-500/40 hover:text-amber-200"
          >
            {showAllRows ? (
              <>
                <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Show Sample (8)</span>
              </>
            ) : (
              <>
                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Expand All {report.results?.length || 30} Questions</span>
              </>
            )}
          </button>
        </div>

        <div className="mt-3 space-y-2">
          {visibleRows.map((row) => (
            <div
              key={row.question_id}
              className="rounded-lg border border-slate-800/80 bg-slate-950/75 p-3 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-[11px] font-bold text-slate-100">
                    {row.question_id}
                  </span>
                  <span className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-teal-300">
                    {row.topic}
                  </span>
                  {row.is_adversarial && (
                    <span className="rounded border border-amber-500/35 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                      Adversarial Trap
                    </span>
                  )}
                </div>

                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                    row.passed
                      ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
                      : 'border-rose-500/35 bg-rose-500/15 text-rose-300'
                  }`}
                >
                  {row.passed ? (
                    <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                  ) : (
                    <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                  )}
                  {row.passed ? 'PASS' : 'FAIL'} • {row.escaped_unsupported_numbers} escaped
                </span>
              </div>

              <p className="mt-1.5 font-medium text-slate-200">{row.question}</p>
              <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                {row.reply}
              </p>

              {row.cited_fact_ids?.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1">
                  {row.cited_fact_ids.map((fid) => (
                    <span
                      key={fid}
                      className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-teal-300"
                    >
                      {fid}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
