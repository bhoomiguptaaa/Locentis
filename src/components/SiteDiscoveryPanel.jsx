import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  BookmarkCheck,
  BookmarkPlus,
  CheckCircle2,
  Crosshair,
  GitCompareArrows,
  Hexagon,
  Loader2,
  MapPin,
  Search,
  SlidersHorizontal,
} from 'lucide-react'
import {
  BUSINESS_CATEGORIES,
  CATEGORY_ECONOMICS_PRESETS,
} from '../constants/categories.js'

const DISCOVERY_CITIES = [
  { slug: 'lucknow', label: 'Lucknow' },
  { slug: 'jaipur', label: 'Jaipur' },
]

const RENT_PRESETS = [
  { label: 'No Cap', value: '' },
  { label: '₹25k', value: '25000' },
  { label: '₹50k', value: '50000' },
  { label: '₹75k', value: '75000' },
  { label: '₹1.2L', value: '120000' },
]

const BUDGET_BADGE_STYLES = {
  within_budget: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
  stretch_budget: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
  over_budget: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
  no_budget_set: 'border-slate-700 bg-slate-800/80 text-slate-300',
}

const BUDGET_BADGE_LABELS = {
  within_budget: 'Within Budget',
  stretch_budget: 'Stretch (+15%)',
  over_budget: 'Over Budget',
  no_budget_set: 'No Cap',
}

function getGradeBadgeCls(grade) {
  if (grade === 'A+' || grade === 'A' || grade === 'B+') {
    return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
  }
  if (grade === 'B' || grade === 'C') {
    return 'border-amber-500/40 bg-amber-500/15 text-amber-300'
  }
  return 'border-rose-500/40 bg-rose-500/15 text-rose-300'
}

/**
 * Right-hand sidebar panel for Zero-Pin Budget-Aware Top-10 H3 Area Discovery.
 */
export default function SiteDiscoveryPanel({
  discoveryCity,
  onCityChange,
  discoveryCategory,
  onCategoryChange,
  discoveryFilters,
  onFiltersChange,
  onSearch,
  isLoading = false,
  error = null,
  discoveryResult = null,
  selectedHexId = null,
  onSelectHex,
  shortlistingHexId = null,
  shortlistedHexIds = new Set(),
  onShortlistHex,
  onInspectHex,
  shortlistCount = 0,
  onOpenShortlist,
}) {
  const [showAdvanced, setShowAdvanced] = useState(false)
  const cardRefs = useRef({})

  useEffect(() => {
    if (!selectedHexId) return
    const targetNode = cardRefs.current[selectedHexId]
    if (targetNode && typeof targetNode.scrollIntoView === 'function') {
      targetNode.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  }, [selectedHexId])

  const defaultCategoryArea =
    CATEGORY_ECONOMICS_PRESETS[discoveryCategory]?.area_sqft ?? 850

  const handleSubmit = (event) => {
    event.preventDefault()
    onSearch?.()
  }

  return (
    <div className="flex flex-col gap-3.5" data-testid="site-discovery-panel">
      {/* Header */}
      <div className="rounded-xl border border-slate-800 bg-slate-950/85 p-3.5">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <Hexagon className="h-4 w-4 text-emerald-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-slate-100">
                Zero-Pin Area Discovery
              </h2>
            </div>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              Rank Top-10 H3 micro-markets by viability, footfall, and INR rent cap without clicking the map.
            </p>
          </div>
          {shortlistCount >= 2 && (
            <button
              type="button"
              onClick={onOpenShortlist}
              className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-teal-500/40 bg-teal-500/15 px-2.5 py-1.5 text-[11px] font-semibold text-teal-200 transition hover:bg-teal-500/25"
            >
              <GitCompareArrows className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Compare ({shortlistCount})</span>
            </button>
          )}
        </div>

        {/* Filter Form */}
        <form onSubmit={handleSubmit} className="mt-3 space-y-3 border-t border-slate-800/80 pt-3">
          {/* City pills */}
          <div>
            <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Pilot Hub
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              {DISCOVERY_CITIES.map(({ slug, label }) => {
                const isActive = discoveryCity === slug
                return (
                  <button
                    key={slug}
                    type="button"
                    onClick={() => onCityChange?.(slug)}
                    aria-pressed={isActive}
                    className={`flex cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                      isActive
                        ? 'border-emerald-500/60 bg-emerald-500/15 text-emerald-200'
                        : 'border-slate-800 bg-slate-900/70 text-slate-300 hover:border-slate-700 hover:text-slate-100'
                    }`}
                  >
                    <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{label}</span>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Business Category pills */}
          <div>
            <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Business Category
            </label>
            <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
              {BUSINESS_CATEGORIES.map(({ id, label }) => {
                const isActive = discoveryCategory === id
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onCategoryChange?.(id)}
                    aria-pressed={isActive}
                    className={`cursor-pointer truncate rounded-lg border px-2 py-1.5 text-[11px] font-medium transition ${
                      isActive
                        ? 'border-teal-500/60 bg-teal-500/15 text-teal-200'
                        : 'border-slate-800 bg-slate-900/70 text-slate-300 hover:border-slate-700 hover:text-slate-100'
                    }`}
                  >
                    {label}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Max Monthly Rent Budget + Quick Presets */}
          <div>
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <label
                htmlFor="discovery-max-rent"
                className="text-[11px] font-semibold uppercase tracking-wider text-slate-400"
              >
                Max Monthly Rent (₹/mo)
              </label>
              <button
                type="button"
                onClick={() => setShowAdvanced((prev) => !prev)}
                className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-medium text-teal-300 hover:text-teal-200"
              >
                <SlidersHorizontal className="h-3 w-3" aria-hidden="true" />
                <span>{showAdvanced ? 'Hide Size & CapEx' : 'Size & CapEx'}</span>
              </button>
            </div>

            <div className="flex items-center gap-2">
              <div className="relative flex-1">
                <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-xs font-semibold text-slate-400">
                  ₹
                </span>
                <input
                  id="discovery-max-rent"
                  type="number"
                  min="5000"
                  step="5000"
                  placeholder="No rent cap"
                  value={discoveryFilters.maxMonthlyRentInr}
                  onChange={(event) =>
                    onFiltersChange?.({
                      ...discoveryFilters,
                      maxMonthlyRentInr: event.target.value,
                    })
                  }
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 py-1.5 pr-3 pl-7 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={isLoading}
                className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg bg-gradient-to-r from-emerald-500 to-teal-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:from-emerald-400 hover:to-teal-400 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isLoading ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Search className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                <span>Find Top 10 Areas</span>
              </button>
            </div>

            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {RENT_PRESETS.map((preset) => {
                const isActive =
                  String(discoveryFilters.maxMonthlyRentInr || '') === preset.value
                return (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() =>
                      onFiltersChange?.(
                        {
                          ...discoveryFilters,
                          maxMonthlyRentInr: preset.value,
                        },
                        { autoSearch: true },
                      )
                    }
                    className={`cursor-pointer rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
                      isActive
                        ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                        : 'border-slate-800 bg-slate-900/70 text-slate-400 hover:border-slate-700 hover:text-slate-200'
                    }`}
                  >
                    {preset.label}
                  </button>
                )
              })}
            </div>
          </div>

          {showAdvanced && (
            <div className="grid grid-cols-2 gap-2 rounded-lg border border-slate-800/80 bg-slate-900/60 p-2.5">
              <div>
                <label
                  htmlFor="discovery-area-sqft"
                  className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-slate-400"
                >
                  Store Area (sq.ft)
                </label>
                <input
                  id="discovery-area-sqft"
                  type="number"
                  min="100"
                  max="20000"
                  step="50"
                  placeholder={String(defaultCategoryArea)}
                  value={discoveryFilters.areaSqft}
                  onChange={(event) =>
                    onFiltersChange?.({
                      ...discoveryFilters,
                      areaSqft: event.target.value,
                    })
                  }
                  className="w-full rounded-md border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="discovery-max-capex"
                  className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-slate-400"
                >
                  Max CapEx (₹)
                </label>
                <input
                  id="discovery-max-capex"
                  type="number"
                  min="100000"
                  step="100000"
                  placeholder="No cap"
                  value={discoveryFilters.maxSetupCapexInr}
                  onChange={(event) =>
                    onFiltersChange?.({
                      ...discoveryFilters,
                      maxSetupCapexInr: event.target.value,
                    })
                  }
                  className="w-full rounded-md border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>
            </div>
          )}

          <label className="flex cursor-pointer items-center gap-2 text-[11px] text-slate-400">
            <input
              type="checkbox"
              checked={Boolean(discoveryFilters.includeOverBudgetFallback)}
              onChange={(event) =>
                onFiltersChange?.(
                  {
                    ...discoveryFilters,
                    includeOverBudgetFallback: event.target.checked,
                  },
                  { autoSearch: true },
                )
              }
              className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-900 text-emerald-500 focus:ring-emerald-500/40"
            />
            <span>Show stretch/over-budget options if &lt;10 fit</span>
          </label>
        </form>
      </div>

      {/* Error state */}
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          {error.message || 'Unable to load discovery ranking right now.'}
        </div>
      )}

      {/* Summary strip */}
      {discoveryResult && (
        <div className="rounded-xl border border-slate-800 bg-slate-950/75 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
              {discoveryResult.budget_applied?.max_monthly_rent_inr != null ||
              discoveryResult.budget_applied?.max_setup_capex_inr != null
                ? `${discoveryResult.hexes_within_budget} / ${discoveryResult.total_hexes_evaluated} hexes within budget`
                : `${discoveryResult.total_hexes_evaluated} hexes ranked`}
            </span>
            <span className="rounded-full border border-cyan-500/35 bg-cyan-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
              {discoveryResult.service_mode === 'delivery' ? 'Delivery Isochrone' : 'Walk-In 1 km'}
            </span>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-slate-300">
            {discoveryResult.summary}
          </p>
        </div>
      )}

      {/* Ranked Top-10 Cards */}
      {isLoading && !discoveryResult ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-slate-800 bg-slate-950/70 p-8 text-xs text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-emerald-400" aria-hidden="true" />
          <span>Ranking H3 micro-markets...</span>
        </div>
      ) : discoveryResult?.top_areas?.length > 0 ? (
        <div className="space-y-2.5">
          {discoveryResult.top_areas.map((area) => {
            const isSelected = selectedHexId === area.hex_id
            const isShortlisted = shortlistedHexIds.has(area.hex_id)
            const isShortlisting = shortlistingHexId === area.hex_id
            const badgeCls =
              BUDGET_BADGE_STYLES[area.budget_fit] || BUDGET_BADGE_STYLES.no_budget_set
            const badgeLabel =
              BUDGET_BADGE_LABELS[area.budget_fit] || area.budget_fit

            return (
              <div
                key={area.hex_id}
                ref={(el) => {
                  if (el) cardRefs.current[area.hex_id] = el
                }}
                onClick={() => onSelectHex?.(area.hex_id)}
                role="button"
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    onSelectHex?.(area.hex_id)
                  }
                }}
                className={`cursor-pointer rounded-xl border p-3.5 transition ${
                  isSelected
                    ? 'border-amber-400/70 bg-amber-500/10 ring-1 ring-amber-400/35'
                    : 'border-slate-800 bg-slate-950/80 hover:border-slate-700'
                }`}
              >
                {/* Header */}
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-emerald-500/20 font-mono text-xs font-bold text-emerald-300">
                      #{area.rank}
                    </span>
                    <div className="min-w-0">
                      <h3 className="truncate text-sm font-semibold text-slate-100">
                        {area.locality_label}
                      </h3>
                      <p className="font-mono text-[10px] text-slate-500">
                        {area.hex_id}
                      </p>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badgeCls}`}
                    >
                      {badgeLabel}
                    </span>
                    <span
                      className={`rounded-md border px-2 py-0.5 font-mono text-xs font-bold ${getGradeBadgeCls(
                        area.grade,
                      )}`}
                    >
                      {area.viability_score.toFixed(1)} • {area.grade}
                    </span>
                  </div>
                </div>

                {/* Economics telemetry strip */}
                <div className="mt-2.5 grid grid-cols-2 gap-1.5 rounded-lg border border-slate-800/80 bg-slate-900/70 p-2 text-[11px]">
                  <div>
                    <span className="text-slate-400">Est. Monthly Rent</span>
                    <p className="font-semibold text-slate-100">
                      ₹{Math.round(area.effective_monthly_rent_inr).toLocaleString('en-IN')}/mo
                      <span className="ml-1 text-[10px] font-normal text-slate-400">
                        (₹{Math.round(area.estimated_rent_mid)}×{area.effective_area_sqft})
                      </span>
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-400">Break-Even / Payback</span>
                    <p className="font-semibold text-slate-100">
                      {area.estimated_break_even_orders_day}/day •{' '}
                      {area.estimated_payback_months != null
                        ? `${area.estimated_payback_months} mo`
                        : 'High Risk'}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-400">WorldPop Density</span>
                    <p className="font-medium text-teal-300">
                      {area.population_density_per_sqkm.toLocaleString('en-IN')}/km²
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-400">OSM Footprint</span>
                    <p className="font-medium text-slate-200">
                      {area.anchor_count} anchors • {area.competitor_count} rivals
                    </p>
                  </div>
                </div>

                {/* Reasons & Risks */}
                <div className="mt-2.5 space-y-1.5 text-[11px] leading-relaxed">
                  {area.reasons?.map((reason, idx) => (
                    <div key={idx} className="flex items-start gap-1.5 text-emerald-200/90">
                      <CheckCircle2
                        className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400"
                        aria-hidden="true"
                      />
                      <span>{reason}</span>
                    </div>
                  ))}
                  {area.risks?.map((risk, idx) => (
                    <div key={idx} className="flex items-start gap-1.5 text-amber-200/90">
                      <AlertTriangle
                        className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400"
                        aria-hidden="true"
                      />
                      <span>{risk}</span>
                    </div>
                  ))}
                </div>

                {/* Actions */}
                <div className="mt-3 flex items-center gap-2 border-t border-slate-800/80 pt-2.5">
                  <button
                    type="button"
                    disabled={isShortlisting}
                    onClick={(event) => {
                      event.stopPropagation()
                      onShortlistHex?.(area)
                    }}
                    className={`inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                      isShortlisted
                        ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-200 hover:bg-emerald-500/25'
                        : 'border-emerald-500/50 bg-emerald-500 text-slate-950 hover:bg-emerald-400'
                    } disabled:cursor-wait disabled:opacity-60`}
                  >
                    {isShortlisting ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        <span>Saving...</span>
                      </>
                    ) : isShortlisted ? (
                      <>
                        <BookmarkCheck className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Shortlisted ✓</span>
                      </>
                    ) : (
                      <>
                        <BookmarkPlus className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Shortlist Area</span>
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={(event) => {
                      event.stopPropagation()
                      onInspectHex?.(area)
                    }}
                    className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-cyan-500/50 hover:text-cyan-200"
                  >
                    <Crosshair className="h-3.5 w-3.5 text-cyan-400" aria-hidden="true" />
                    <span>Inspect Pin</span>
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      ) : discoveryResult ? (
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-5 text-center text-xs text-slate-400">
          No areas matched your strict rent/CapEx filter. Enable fallback options above or raise the rent budget.
        </div>
      ) : null}
    </div>
  )
}
