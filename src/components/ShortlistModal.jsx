import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  Bookmark,
  Check,
  Clock,
  Cpu,
  FileDown,
  FolderKanban,
  GitCompareArrows,
  Loader2,
  LogIn,
  MapPin,
  Sparkles,
  Trash2,
  Trophy,
  X,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  compareShortlistedSites,
  downloadProjectPdfReport,
} from '../services/spatialApi.js'
import { CATEGORY_LABELS } from '../constants/categories.js'

const SITE_COLORS = ['#10b981', '#22d3ee', '#f59e0b']

function getRentSourceLabel(site) {
  const source = site?.site_analysis?.scoring?.estimated_rent_inr_sqft?.source
  return source === 'user_quoted' ? 'Quoted Rent' : 'Est. Rent'
}

function formatInr(amount) {
  const num = Number(amount || 0)
  const sign = num < 0 ? '-' : ''
  const abs = Math.abs(num)
  if (abs >= 10000000) return `${sign}₹${(abs / 10000000).toFixed(2)} Cr`
  if (abs >= 100000) return `${sign}₹${(abs / 100000).toFixed(2)} L`
  return `${sign}₹${Math.round(abs).toLocaleString('en-IN')}`
}

function findWinnerIds(sites, selector, { lowerIsBetter = false, ignoreNull = false } = {}) {
  const eligible = ignoreNull
    ? sites.filter((s) => selector(s) !== null && selector(s) !== undefined)
    : sites
  if (eligible.length === 0) return new Set()

  const values = eligible.map((s) => Number(selector(s)))
  const targetVal = lowerIsBetter ? Math.min(...values) : Math.max(...values)
  return new Set(
    eligible.filter((s) => Number(selector(s)) === targetVal).map((s) => s.id),
  )
}

/**
 * Full-width dark-slate Shortlist & 2-to-3 Site Head-to-Head Comparison Modal.
 *
 * @param {object} props
 * @param {boolean} props.isOpen
 * @param {() => void} props.onClose
 * @param {Array<object>} props.shortlistItems
 * @param {(siteId: string) => Promise<void>} props.onDeleteSite
 * @param {(siteSummary: object) => void} props.onLoadSite
 */
export default function ShortlistModal({
  isOpen,
  onClose,
  shortlistItems,
  onDeleteSite,
  onLoadSite,
  currentUser = null,
  activeProject = null,
  onOpenAuth,
}) {
  const [selectedIds, setSelectedIds] = useState([])
  const [deletingId, setDeletingId] = useState(null)
  const [isComparing, setIsComparing] = useState(false)
  const [compareError, setCompareError] = useState(null)
  const [comparisonData, setComparisonData] = useState(null)
  const [isExportingPdf, setIsExportingPdf] = useState(false)
  const [pdfError, setPdfError] = useState('')

  useEffect(() => {
    if (!isOpen) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const availableIds = new Set(shortlistItems.map((item) => item.id))
  const activeSelectedIds = selectedIds.filter((id) => availableIds.has(id))

  const toggleSelect = (siteId) => {
    setCompareError(null)
    setSelectedIds((prev) => {
      const cleaned = prev.filter((id) => availableIds.has(id))
      if (cleaned.includes(siteId)) {
        return cleaned.filter((id) => id !== siteId)
      }
      if (cleaned.length >= 3) return cleaned
      return [...cleaned, siteId]
    })
  }

  const handleDelete = async (siteId) => {
    setDeletingId(siteId)
    try {
      await onDeleteSite(siteId)
      setSelectedIds((prev) => prev.filter((id) => id !== siteId))
    } finally {
      setDeletingId(null)
    }
  }

  const handleCompare = async () => {
    if (activeSelectedIds.length < 2 || activeSelectedIds.length > 3) return
    setIsComparing(true)
    setCompareError(null)
    try {
      const result = await compareShortlistedSites(activeSelectedIds)
      setComparisonData(result)
    } catch (error) {
      setCompareError(error)
    } finally {
      setIsComparing(false)
    }
  }

  const handleLoadAndClose = (item) => {
    onLoadSite(item)
    onClose()
  }

  const handleExportProjectPdf = async () => {
    if (shortlistItems.length === 0 || isExportingPdf) return
    setIsExportingPdf(true)
    setPdfError('')
    try {
      await downloadProjectPdfReport({
        projectId: currentUser && activeProject ? activeProject.id : null,
        title: activeProject?.name || 'Locentis Site Shortlist',
      })
    } catch (error) {
      setPdfError(error?.message || 'Unable to generate PDF shortlist report.')
    } finally {
      setIsExportingPdf(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="shortlist-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 p-3 backdrop-blur-sm sm:p-6"
    >
      <div className="max-h-[92vh] w-full max-w-5xl overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl shadow-black/75">
        {/* Modal Header */}
        <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/95 px-5 py-4 backdrop-blur-md">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-teal-500/30 bg-teal-500/15 text-teal-400">
              {comparisonData ? (
                <GitCompareArrows className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Bookmark className="h-4 w-4" aria-hidden="true" />
              )}
            </div>
            <div>
              <h2
                id="shortlist-modal-title"
                className="text-base font-semibold text-slate-100"
              >
                {comparisonData
                  ? `Head-to-Head Site Comparison (${comparisonData.sites.length} Sites)`
                  : `Saved Site Shortlist (${shortlistItems.length})`}
              </h2>
              <p className="text-xs text-slate-400">
                {comparisonData
                  ? 'LVI spatial scores, INR unit economics, and grounded AI recommendation'
                  : 'Select 2 to 3 saved candidate sites to compare side-by-side'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!comparisonData && (
              <button
                type="button"
                disabled={shortlistItems.length === 0 || isExportingPdf}
                onClick={handleExportProjectPdf}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs font-semibold text-slate-200 transition hover:border-teal-500/50 hover:text-teal-200 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {isExportingPdf ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    <span>Exporting PDF...</span>
                  </>
                ) : (
                  <>
                    <FileDown className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
                    <span>Export PDF Report</span>
                  </>
                )}
              </button>
            )}

            {comparisonData ? (
              <button
                type="button"
                onClick={() => setComparisonData(null)}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:text-emerald-300"
              >
                <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Back to Saved Sites</span>
              </button>
            ) : (
              <button
                type="button"
                disabled={
                  activeSelectedIds.length < 2 ||
                  activeSelectedIds.length > 3 ||
                  isComparing
                }
                onClick={handleCompare}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:from-emerald-400 hover:to-teal-400 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {isComparing ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    <span>Comparing...</span>
                  </>
                ) : (
                  <>
                    <GitCompareArrows className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Compare Selected ({activeSelectedIds.length})</span>
                  </>
                )}
              </button>
            )}

            <button
              type="button"
              onClick={onClose}
              aria-label="Close shortlist modal"
              className="cursor-pointer rounded-xl border border-slate-800 bg-slate-950/70 p-2 text-slate-400 transition hover:border-slate-700 hover:text-slate-100"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="p-5">
          {!comparisonData && (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800/90 bg-slate-950/75 px-3.5 py-2 text-xs">
              {currentUser ? (
                <div className="flex items-center gap-2 text-emerald-200">
                  <FolderKanban className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                  <span>
                    Active Project:{' '}
                    <strong>{activeProject?.name || 'All Saved Sites'}</strong>
                  </span>
                </div>
              ) : (
                <>
                  <span className="text-slate-400">
                    Guest Demo Shortlist — Sign in to organize into saved projects
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      onClose?.()
                      onOpenAuth?.()
                    }}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 transition hover:bg-emerald-500/25"
                  >
                    <LogIn className="h-3 w-3" aria-hidden="true" />
                    <span>Sign In</span>
                  </button>
                </>
              )}
            </div>
          )}

          {pdfError && (
            <div
              role="alert"
              className="mb-4 rounded-xl border border-rose-500/35 bg-rose-950/20 p-3 text-xs text-rose-200"
            >
              {pdfError}
            </div>
          )}

          {compareError && (
            <div
              role="alert"
              className={`mb-4 flex items-center gap-2 rounded-xl border p-3 text-xs ${
                compareError.code === 'RATE_LIMITED' || compareError.status === 429
                  ? 'border-amber-500/40 bg-amber-950/25 text-amber-200'
                  : 'border-rose-500/35 bg-rose-950/20 text-rose-200'
              }`}
            >
              {(compareError.code === 'RATE_LIMITED' ||
                compareError.status === 429) && (
                <Clock
                  className="h-3.5 w-3.5 shrink-0 text-amber-300"
                  aria-hidden="true"
                />
              )}
              <span>
                {compareError.code === 'RATE_LIMITED' ||
                compareError.status === 429
                  ? `Rate limit reached — retry in ${compareError.retryAfterSeconds || 60}s`
                  : compareError.message || 'Unable to compare selected sites.'}
              </span>
            </div>
          )}

          {comparisonData ? (
            <ComparisonMatrixView
              comparisonData={comparisonData}
              onLoadSite={handleLoadAndClose}
            />
          ) : shortlistItems.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 bg-slate-950/60 p-10 text-center">
              <Bookmark
                className="mx-auto mb-3 h-8 w-8 text-teal-400"
                aria-hidden="true"
              />
              <h3 className="text-sm font-semibold text-slate-100">
                No shortlisted sites yet
              </h3>
              <p className="mt-1.5 text-xs text-slate-400">
                Scan any Indian city or pin on the map, then click{' '}
                <strong className="text-slate-200">Shortlist Site</strong> in
                the Site Score tab to save candidates here.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {shortlistItems.map((item) => {
                const isSelected = activeSelectedIds.includes(item.id)
                const disableCheckbox =
                  !isSelected && activeSelectedIds.length >= 3
                const catLabel =
                  CATEGORY_LABELS[item.business_category] ||
                  item.business_category

                return (
                  <div
                    key={item.id}
                    className={`flex flex-col justify-between rounded-xl border p-4 transition ${
                      isSelected
                        ? 'border-emerald-500/55 bg-emerald-500/10 ring-1 ring-emerald-500/25'
                        : 'border-slate-800 bg-slate-950/75'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-2.5">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          disabled={disableCheckbox}
                          onChange={() => toggleSelect(item.id)}
                          aria-label={`Select ${item.label} for comparison`}
                          className="mt-1 h-4 w-4 shrink-0 cursor-pointer rounded border-slate-700 accent-emerald-400 disabled:cursor-not-allowed disabled:opacity-40"
                        />
                        <div className="min-w-0">
                          <h3 className="truncate text-sm font-semibold text-slate-100">
                            {item.label}
                          </h3>
                          <p className="mt-0.5 text-xs text-slate-400">
                            {item.city_name} • {catLabel} • {item.radius_m}m
                          </p>
                        </div>
                      </label>

                      <span className="shrink-0 rounded-lg border border-emerald-500/35 bg-emerald-500/15 px-2 py-0.5 font-mono text-xs font-bold text-emerald-300">
                        {item.viability_score.toFixed(1)} ({item.grade})
                      </span>
                    </div>

                    <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-slate-800/80 bg-slate-900/60 px-3 py-2 text-[11px]">
                      <div>
                        <span className="block text-[10px] text-slate-500">
                          {getRentSourceLabel(item)}
                        </span>
                        <span className="font-mono font-semibold text-slate-200">
                          ₹{Math.round(item.estimated_rent_mid)}/sq.ft
                        </span>
                      </div>
                      <div>
                        <span className="block text-[10px] text-slate-500">
                          Break-Even
                        </span>
                        <span className="font-mono font-semibold text-slate-200">
                          {item.break_even_orders_day}/day
                        </span>
                      </div>
                      <div>
                        <span className="block text-[10px] text-slate-500">
                          Payback
                        </span>
                        <span className="font-mono font-semibold text-teal-300">
                          {item.payback_months !== null
                            ? `${item.payback_months} mo`
                            : 'No Payback'}
                        </span>
                      </div>
                    </div>

                    <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-800/75 pt-2.5">
                      <button
                        type="button"
                        onClick={() => handleLoadAndClose(item)}
                        className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition hover:border-emerald-500/40 hover:text-emerald-300"
                      >
                        <MapPin className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                        <span>Load on Map</span>
                      </button>

                      <button
                        type="button"
                        disabled={deletingId === item.id}
                        onClick={() => handleDelete(item.id)}
                        aria-label={`Delete ${item.label}`}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-800 px-2.5 py-1.5 text-xs text-slate-400 transition hover:border-rose-500/40 hover:bg-rose-500/10 hover:text-rose-300 disabled:opacity-50"
                      >
                        {deletingId === item.id ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        ) : (
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                        <span>Delete</span>
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function ComparisonMatrixView({ comparisonData, onLoadSite }) {
  const { sites, metric_winners: winners, ai_verdict: verdict } = comparisonData
  const winningSite = sites.find((s) => s.id === verdict.recommended_site_id) || sites[0]
  const isLiveGemini = verdict.source === 'live-gemini'

  const chartData = [
    'Demand Pull',
    'Competitive Headroom',
    'Ecosystem Synergy',
    'Accessibility',
  ].map((metricLabel, idx) => {
    const row = { metric: metricLabel }
    sites.forEach((site, siteIdx) => {
      const sub = site.site_analysis.scoring.factor_breakdown.sub_scores
      const values = [
        sub.demand_pull,
        sub.competitive_headroom,
        sub.ecosystem_synergy,
        sub.accessibility,
      ]
      row[`site_${siteIdx}`] = values[idx]
    })
    return row
  })

  const matrixRows = [
    {
      label: 'LVI Score',
      winners: new Set([winners.highest_viability_id]),
      render: (s) => `${s.viability_score.toFixed(1)} / 100`,
    },
    {
      label: 'Grade',
      winners: new Set([winners.highest_viability_id]),
      render: (s) => `Grade ${s.grade}`,
    },
    {
      label: 'Demand Pull',
      winners: new Set([winners.strongest_demand_id]),
      render: (s) =>
        `${s.site_analysis.scoring.factor_breakdown.sub_scores.demand_pull.toFixed(1)}/100`,
    },
    {
      label: 'Competitive Headroom',
      winners: new Set([winners.lowest_competition_pressure_id]),
      render: (s) =>
        `${s.site_analysis.scoring.factor_breakdown.sub_scores.competitive_headroom.toFixed(1)}/100`,
    },
    {
      label: 'Ecosystem Synergy',
      winners: findWinnerIds(
        sites,
        (s) => s.site_analysis.scoring.factor_breakdown.sub_scores.ecosystem_synergy,
      ),
      render: (s) =>
        `${s.site_analysis.scoring.factor_breakdown.sub_scores.ecosystem_synergy.toFixed(1)}/100`,
    },
    {
      label: 'Accessibility',
      winners: findWinnerIds(
        sites,
        (s) => s.site_analysis.scoring.factor_breakdown.sub_scores.accessibility,
      ),
      render: (s) =>
        `${s.site_analysis.scoring.factor_breakdown.sub_scores.accessibility.toFixed(1)}/100`,
    },
    {
      label: 'Competitors vs. Anchors',
      winners: findWinnerIds(
        sites,
        (s) => s.site_analysis.counts.demand_anchors - s.site_analysis.counts.competitors,
      ),
      render: (s) =>
        `${s.site_analysis.counts.competitors} rivals / ${s.site_analysis.counts.demand_anchors} anchors`,
    },
    {
      label: 'Risk Flags',
      winners: findWinnerIds(
        sites,
        (s) => s.site_analysis.scoring.risk_flags.length,
        { lowerIsBetter: true },
      ),
      render: (s) =>
        s.site_analysis.scoring.risk_flags.length > 0
          ? s.site_analysis.scoring.risk_flags
              .map((f) => f.replace(/_/g, ' '))
              .join(', ')
          : 'None',
    },
    {
      label: 'Rent Est. / Quoted (₹/sq.ft/mo)',
      winners: new Set([winners.lowest_rent_id]),
      render: (s) =>
        `${
          s.site_analysis?.scoring?.estimated_rent_inr_sqft?.source === 'user_quoted'
            ? 'Quoted'
            : 'Est.'
        } ₹${Math.round(s.estimated_rent_mid)}/sq.ft/mo`,
    },
    {
      label: 'Break-Even Orders/Day',
      winners: findWinnerIds(sites, (s) => s.break_even_orders_day, {
        lowerIsBetter: true,
      }),
      render: (s) => `${s.break_even_orders_day} / day`,
    },
    {
      label: 'Base Monthly Net Profit (₹)',
      winners: findWinnerIds(
        sites,
        (s) => s.unit_economics.scenarios.base.monthly_net_profit_inr,
      ),
      render: (s) =>
        formatInr(s.unit_economics.scenarios.base.monthly_net_profit_inr),
    },
    {
      label: 'Payback Period (months)',
      winners: winners.fastest_payback_id
        ? new Set([winners.fastest_payback_id])
        : new Set(),
      render: (s) =>
        s.payback_months !== null ? `${s.payback_months} mo` : 'No Payback',
    },
  ]

  return (
    <div className="space-y-5">
      {/* AI Decision Verdict Card */}
      <section className="rounded-xl border border-emerald-500/35 bg-emerald-950/15 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/45 bg-emerald-500/20 px-3 py-0.5 text-xs font-semibold text-emerald-200">
              <Trophy className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
              Recommended: {winningSite.label}
            </span>

            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
                isLiveGemini
                  ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
                  : 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
              }`}
            >
              {isLiveGemini ? (
                <>
                  <Sparkles className="h-3 w-3" aria-hidden="true" />
                  <span>Live Gemini AI • {verdict.model}</span>
                </>
              ) : (
                <>
                  <Cpu className="h-3 w-3" aria-hidden="true" />
                  <span>Deterministic Analyst</span>
                </>
              )}
            </span>
          </div>

          <button
            type="button"
            onClick={() => onLoadSite(winningSite)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400"
          >
            <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Load Winner on Map</span>
          </button>
        </div>

        <h3 className="mt-3 text-sm font-semibold text-slate-100">
          {verdict.headline}
        </h3>
        <p className="mt-1.5 text-xs leading-relaxed text-slate-300 sm:text-sm">
          {verdict.comparison_summary}
        </p>

        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
          {verdict.site_tradeoffs.map((tradeoff) => (
            <div
              key={tradeoff.site_id}
              className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3"
            >
              <p className="text-xs font-semibold text-slate-100">
                {tradeoff.label}
              </p>
              <p className="mt-1.5 text-[11px] leading-relaxed text-emerald-300">
                <strong className="font-semibold">Best for:</strong>{' '}
                {tradeoff.best_for}
              </p>
              <p className="mt-1 text-[11px] leading-relaxed text-amber-300">
                <strong className="font-semibold">Key risk:</strong>{' '}
                {tradeoff.key_risk}
              </p>
            </div>
          ))}
        </div>

        {verdict.decision_criteria?.length > 0 && (
          <ul className="mt-3 space-y-1 border-t border-emerald-500/20 pt-3">
            {verdict.decision_criteria.map((criterion) => (
              <li
                key={criterion}
                className="flex items-start gap-2 text-xs text-slate-300"
              >
                <Check
                  className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400"
                  aria-hidden="true"
                />
                <span>{criterion}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Grouped Recharts BarChart (4 Sub-Scores) */}
      <section className="rounded-xl border border-slate-800 bg-slate-950/75 p-4">
        <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-300">
          4-Factor LVI Sub-Score Comparison (0–100)
        </h3>
        <div className="w-full min-w-0">
          <ResponsiveContainer width="100%" height={230}>
            <BarChart
              data={chartData}
              margin={{ top: 6, right: 12, left: -10, bottom: 0 }}
            >
              <CartesianGrid
                stroke="#1e293b"
                strokeDasharray="3 3"
                vertical={false}
              />
              <XAxis
                dataKey="metric"
                stroke="#475569"
                tick={{ fill: '#cbd5e1', fontSize: 11 }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                domain={[0, 100]}
                stroke="#475569"
                tick={{ fill: '#94a3b8', fontSize: 10 }}
                tickLine={false}
                axisLine={false}
                width={34}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: 'rgba(2, 6, 23, 0.96)',
                  borderColor: 'rgba(51, 65, 85, 0.85)',
                  borderRadius: '0.75rem',
                  fontSize: '12px',
                  color: '#f1f5f9',
                }}
                cursor={{ fill: 'rgba(15, 23, 42, 0.55)' }}
              />
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
              {sites.map((site, idx) => (
                <Bar
                  key={site.id}
                  dataKey={`site_${idx}`}
                  name={site.label}
                  fill={SITE_COLORS[idx % SITE_COLORS.length]}
                  radius={[5, 5, 0, 0]}
                  barSize={22}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* 12-Row Comparative Metric Matrix */}
      <section className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/75">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 bg-slate-950">
              <th className="px-4 py-3 font-medium text-slate-400">Metric</th>
              {sites.map((site, idx) => (
                <th key={site.id} className="px-4 py-3 font-semibold text-slate-100">
                  <div className="flex items-center gap-2">
                    <span
                      className="h-2.5 w-2.5 rounded-full"
                      style={{
                        backgroundColor: SITE_COLORS[idx % SITE_COLORS.length],
                      }}
                    />
                    <span>{site.label}</span>
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {matrixRows.map((row) => (
              <tr key={row.label} className="hover:bg-slate-900/40">
                <td className="px-4 py-2.5 font-medium text-slate-300">
                  {row.label}
                </td>
                {sites.map((site) => {
                  const isWinner = row.winners.has(site.id)
                  return (
                    <td
                      key={site.id}
                      className={`px-4 py-2.5 font-mono text-xs ${
                        isWinner
                          ? 'bg-emerald-500/10 font-semibold text-emerald-300'
                          : 'text-slate-300'
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5">
                        <span>{row.render(site)}</span>
                        {isWinner && (
                          <Trophy
                            className="h-3 w-3 shrink-0 text-emerald-400"
                            aria-hidden="true"
                          />
                        )}
                      </span>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}
