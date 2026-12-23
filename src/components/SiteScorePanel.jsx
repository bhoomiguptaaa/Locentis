import { useState } from 'react'
import {
  AlertTriangle,
  Bookmark,
  BookmarkCheck,
  Building2,
  Compass,
  Database,
  Gauge,
  Layers,
  Loader2,
  Radio,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Target,
  Users,
  X,
} from 'lucide-react'

const POPULATION_SOURCE_LABELS = {
  'worldpop-postgis': 'WorldPop PostGIS',
  'worldpop-pilot-grid': 'WorldPop Grid',
  'urban-density-estimate': 'Estimated',
}

const DENSITY_TIER_BADGES = {
  very_high: {
    label: 'Very High',
    classes: 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300',
  },
  high: {
    label: 'High',
    classes: 'border-cyan-500/35 bg-cyan-500/15 text-cyan-300',
  },
  moderate: {
    label: 'Moderate',
    classes: 'border-amber-500/35 bg-amber-500/15 text-amber-300',
  },
  low: {
    label: 'Low',
    classes: 'border-slate-600/80 bg-slate-800/80 text-slate-300',
  },
}
import {
  CATEGORY_LABELS,
  FALLBACK_SCORING_WEIGHTS,
} from '../constants/categories.js'

const CLUSTER_STATE_META = {
  optimal_hub: {
    label: 'Optimal Hub',
    cls: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
  },
  emerging_cluster: {
    label: 'Emerging Cluster',
    cls: 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300',
  },
  underserved: {
    label: 'Underserved',
    cls: 'border-slate-700 bg-slate-800/80 text-slate-300',
  },
  oversaturated: {
    label: 'Oversaturated',
    cls: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
  },
}

const RISK_FLAG_STYLES = {
  HYPER_LOCAL_CANNIBALIZATION: {
    label: 'Hyper-Local Cannibalization (<200m)',
    cls: 'border-rose-500/35 bg-rose-500/10 text-rose-300',
  },
  SATURATED_CATCHMENT: {
    label: 'Saturated Catchment',
    cls: 'border-amber-500/35 bg-amber-500/10 text-amber-300',
  },
  LOW_ANCHOR_DENSITY: {
    label: 'Low Anchor Density',
    cls: 'border-amber-500/35 bg-amber-500/10 text-amber-300',
  },
  SPARSE_OSM_DATA: {
    label: 'Sparse OSM Data',
    cls: 'border-slate-700 bg-slate-800/80 text-slate-300',
  },
}

const COMPASS_ORDER = ['NW', 'NE', 'SW', 'SE']

const WEIGHT_CONTROLS = [
  { key: 'demand', label: 'Demand Pull' },
  { key: 'competition', label: 'Competitive Headroom' },
  { key: 'synergy', label: 'Ecosystem Synergy' },
  { key: 'accessibility', label: 'Accessibility' },
]

function formatCatchmentSummary(catchment, fallbackRadiusM) {
  if (!catchment) {
    return `Walk-In • ${fallbackRadiusM}m Radius`
  }

  const providerLabels = {
    valhalla: 'Valhalla',
    openrouteservice: 'OpenRouteService',
    'estimated-road-isochrone': 'Road Estimate',
    'geodesic-radius': 'Geodesic',
  }
  const providerLabel = providerLabels[catchment.provider] || catchment.provider

  if (catchment.mode === 'delivery') {
    const mins = catchment.travel_time_min || 15
    return `Delivery • ${mins}-min Isochrone (${providerLabel}) • ${catchment.area_sqkm} km²`
  }

  const radiusLabel =
    catchment.radius_m >= 1000
      ? `${
          catchment.radius_m % 1000 === 0
            ? catchment.radius_m / 1000
            : (catchment.radius_m / 1000).toFixed(1)
        } km`
      : `${catchment.radius_m} m`
  return `Walk-In • ${radiusLabel} Radius • ${catchment.area_sqkm} km²`
}

function getGradeStyles(grade) {
  if (grade === 'A+' || grade === 'A') {
    return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
  }
  if (grade === 'B+' || grade === 'B') {
    return 'border-teal-500/40 bg-teal-500/15 text-teal-300'
  }
  return 'border-amber-500/40 bg-amber-500/15 text-amber-300'
}

/**
 * Explainable Site Score panel rendering live OpenStreetMap + LVI scoring results,
 * risk flags, tunable weight sliders, a 4-quadrant compass, and INR rent estimate.
 *
 * @param {object} props
 * @param {object | null} props.siteAnalysis
 * @param {boolean} props.isAnalyzing
 * @param {Error | null} props.analysisError
 * @param {string} props.scanCategory
 * @param {number} props.scanRadius
 * @param {{ demand: number, competition: number, synergy: number, accessibility: number }} props.scoringWeights
 * @param {(weights: object) => void} props.onWeightsChange
 * @param {() => void} props.onResetWeights
 * @param {() => void} props.onRetryScan
 * @param {{ lat: number, lng: number } | null} props.targetCoords
 */
export default function SiteScorePanel({
  siteAnalysis,
  isAnalyzing,
  analysisError,
  scanCategory,
  scanRadius,
  scoringWeights,
  onWeightsChange,
  onResetWeights,
  onRetryScan,
  targetCoords,
  onSaveToShortlist,
  isSavingShortlist = false,
  isSiteShortlisted = false,
  shortlistError = null,
  userRentInrSqft = null,
  onApplyUserRent,
  onResetUserRent,
}) {
  const [isWeightsOpen, setIsWeightsOpen] = useState(false)
  const [isShortlistFormOpen, setIsShortlistFormOpen] = useState(false)
  const [shortlistLabel, setShortlistLabel] = useState('')
  const [rentDraft, setRentDraft] = useState(null)

  const rentEstimate = siteAnalysis?.scoring?.estimated_rent_inr_sqft
  const rentSource = rentEstimate?.source
  const rentQuotedValue = rentEstimate?.user_quoted_inr_sqft
  const rentInput =
    rentDraft !== null
      ? rentDraft
      : rentSource === 'user_quoted' && rentQuotedValue != null
        ? String(rentQuotedValue)
        : ''

  if (isAnalyzing && !siteAnalysis) {
    return <SiteScoreSkeleton targetCoords={targetCoords} />
  }

  if (analysisError && !siteAnalysis) {
    return (
      <SiteErrorCard
        error={analysisError}
        onRetryScan={onRetryScan}
        canRetry={Boolean(targetCoords)}
      />
    )
  }

  if (!siteAnalysis) {
    return (
      <div className="flex flex-1 flex-col justify-center rounded-xl border border-dashed border-slate-800 bg-slate-950/60 p-5 text-center">
        <div className="mx-auto mb-3.5 flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
          <Target className="h-5 w-5" aria-hidden="true" />
        </div>
        <h3 className="text-base font-semibold text-slate-100">
          Live Site Viability Scanner
        </h3>
        <p className="mt-2 text-xs leading-relaxed text-slate-400 sm:text-sm">
          Pick an Indian Quick Hub above or click anywhere inside India on the
          map to scan OpenStreetMap POIs and score site viability.
        </p>
        <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-[11px] text-slate-500">
          <span className="rounded-md border border-slate-800 bg-slate-900/80 px-2 py-1">
            Category: {scanCategory.replace('_', ' ')}
          </span>
          <span className="rounded-md border border-slate-800 bg-slate-900/80 px-2 py-1">
            Radius: {scanRadius}m
          </span>
        </div>
      </div>
    )
  }

  const {
    scoring,
    counts,
    cache_hit: cacheHit,
    data_source: dataSource,
    location,
    radius_m: radiusM,
  } = siteAnalysis
  const isPostgisGeofabrik = dataSource === 'postgis-geofabrik'
  const breakdown = scoring.factor_breakdown
  const subScores = breakdown.sub_scores
  const contributions = breakdown.contributions
  const normWeights = breakdown.normalized_weights
  const rent = scoring.estimated_rent_inr_sqft
  const categoryProfile = scoring.category_profile
  const clusterDynamics = scoring.cluster_dynamics
  const safeWeights =
    scoringWeights || categoryProfile?.default_weights || FALLBACK_SCORING_WEIGHTS
  const clusterMeta =
    CLUSTER_STATE_META[clusterDynamics?.cluster_state] ||
    CLUSTER_STATE_META.underserved
  const decayLabel =
    categoryProfile?.default_mode === 'delivery'
      ? 'Delivery Broad Decay'
      : 'Walk-In Steep Decay'

  const factors = [
    {
      key: 'demand',
      label: 'Demand Pull',
      score: subScores.demand_pull,
      pts: contributions.demand,
      barCls: 'from-emerald-500 to-teal-400',
    },
    {
      key: 'competition',
      label: 'Competitive Headroom',
      score: subScores.competitive_headroom,
      pts: contributions.competition,
      barCls: 'from-teal-500 to-cyan-400',
    },
    {
      key: 'synergy',
      label: 'Ecosystem Synergy',
      score: subScores.ecosystem_synergy,
      pts: contributions.synergy,
      barCls: 'from-cyan-500 to-sky-400',
    },
    {
      key: 'accessibility',
      label: 'Accessibility',
      score: subScores.accessibility,
      pts: contributions.accessibility,
      barCls: 'from-emerald-400 to-lime-400',
    },
  ]

  return (
    <div className="flex flex-col gap-3.5">
      {/* Live update / partial error banners */}
      {isAnalyzing && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          <span>Scanning OpenStreetMap POIs around target pin...</span>
        </div>
      )}

      {analysisError && (
        <SiteErrorCard
          error={analysisError}
          onRetryScan={onRetryScan}
          canRetry={Boolean(targetCoords)}
          compact
        />
      )}

      {/* Viability Score Header */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <Gauge
                className="h-4 w-4 text-emerald-400"
                aria-hidden="true"
              />
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Locentis Viability Index
              </span>
            </div>

            <div className="mt-1.5 flex items-baseline gap-2.5">
              <span className="text-3xl font-bold tracking-tight text-slate-50">
                {scoring.viability_score.toFixed(1)}
              </span>
              <span className="text-xs font-medium text-slate-500">/ 100</span>
              <span
                className={`rounded-lg border px-2 py-0.5 text-xs font-bold ${getGradeStyles(
                  scoring.grade,
                )}`}
              >
                Grade {scoring.grade}
              </span>
            </div>
          </div>

          <div className="flex flex-col items-end gap-1.5">
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                isPostgisGeofabrik
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                  : cacheHit
                    ? 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
                    : 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
              }`}
            >
              {isPostgisGeofabrik ? (
                <>
                  <Database className="h-3 w-3" aria-hidden="true" />
                  <span>PostGIS • Geofabrik</span>
                </>
              ) : cacheHit ? (
                <>
                  <Database className="h-3 w-3" aria-hidden="true" />
                  <span>SQLite Cache</span>
                </>
              ) : (
                <>
                  <Radio className="h-3 w-3" aria-hidden="true" />
                  <span>Live OSM</span>
                </>
              )}
            </span>

            <span className="rounded-full border border-slate-700/80 bg-slate-900 px-2 py-0.5 text-[10px] font-medium capitalize text-slate-300">
              {scoring.confidence} confidence
            </span>
          </div>
        </div>

        <p className="mt-2 font-mono text-[11px] text-slate-400">
          Pin: {location.lat.toFixed(4)}°, {location.lng.toFixed(4)}° • {radiusM}m radius
        </p>

        <div className="mt-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
              siteAnalysis.catchment?.mode === 'delivery'
                ? 'border-cyan-500/35 bg-cyan-500/10 text-cyan-300'
                : 'border-slate-700/80 bg-slate-900/90 text-slate-300'
            }`}
          >
            <Compass className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>{formatCatchmentSummary(siteAnalysis.catchment, radiusM)}</span>
          </span>
        </div>

        {scoring.population && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-700/70 bg-slate-900/70 px-2.5 py-1.5 text-[11px] text-slate-300">
            <Users className="h-3.5 w-3.5 shrink-0 text-emerald-400" aria-hidden="true" />
            <span className="font-medium text-slate-100">
              ~{Number(scoring.population.estimated_population || 0).toLocaleString('en-IN')}{' '}
              residents
            </span>
            <span className="text-slate-500">•</span>
            <span className="font-mono text-[10px] text-slate-300">
              {Math.round(Number(scoring.population.density_per_sqkm || 0)).toLocaleString(
                'en-IN'
              )}
              /km²
            </span>
            <span
              className={`rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${
                (
                  DENSITY_TIER_BADGES[scoring.population.density_tier] ||
                  DENSITY_TIER_BADGES.moderate
                ).classes
              }`}
            >
              {
                (
                  DENSITY_TIER_BADGES[scoring.population.density_tier] ||
                  DENSITY_TIER_BADGES.moderate
                ).label
              }
            </span>
            <span className="ml-auto text-[10px] text-slate-400">
              {POPULATION_SOURCE_LABELS[scoring.population.source] || 'Estimated'}
            </span>
          </div>
        )}

        {/* Shortlist Site Controls */}
        <div className="mt-3 border-t border-slate-800/75 pt-2.5">
          {isSiteShortlisted ? (
            <div className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300">
              <BookmarkCheck className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Saved to Shortlist</span>
            </div>
          ) : isShortlistFormOpen ? (
            <form
              onSubmit={async (event) => {
                event.preventDefault()
                const trimmed = shortlistLabel.trim()
                if (!trimmed || isSavingShortlist) return
                const saved = await onSaveToShortlist?.({ label: trimmed })
                if (saved) {
                  setIsShortlistFormOpen(false)
                }
              }}
              className="flex flex-wrap items-center gap-1.5"
            >
              <input
                type="text"
                value={shortlistLabel}
                onChange={(event) => setShortlistLabel(event.target.value)}
                placeholder="Label (e.g., Bengaluru • Cafes & F&B)"
                aria-label="Shortlist site label"
                className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
              />
              <button
                type="submit"
                disabled={!shortlistLabel.trim() || isSavingShortlist}
                className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-lg bg-emerald-500 px-2.5 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
              >
                {isSavingShortlist ? (
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                ) : (
                  <Bookmark className="h-3 w-3" aria-hidden="true" />
                )}
                <span>Save</span>
              </button>
              <button
                type="button"
                onClick={() => setIsShortlistFormOpen(false)}
                aria-label="Cancel shortlisting"
                className="cursor-pointer rounded-lg border border-slate-800 p-1.5 text-slate-400 hover:text-slate-200"
              >
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            </form>
          ) : (
            <button
              type="button"
              onClick={() => {
                const cityLabel = location.city_name || 'India Pin'
                const catLabel =
                  CATEGORY_LABELS[siteAnalysis.business_category] ||
                  siteAnalysis.business_category
                setShortlistLabel(`${cityLabel} • ${catLabel}`)
                setIsShortlistFormOpen(true)
              }}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-900/90 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-teal-500/40 hover:text-teal-200"
            >
              <Bookmark className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
              <span>Shortlist Site</span>
            </button>
          )}

          {shortlistError && (
            <p className="mt-1.5 text-[11px] text-rose-300">
              {shortlistError.message || 'Could not save site to shortlist.'}
            </p>
          )}
        </div>

        {/* POI count chips */}
        <div className="mt-3 grid grid-cols-3 gap-2">
          <div className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-2.5 py-1.5 text-center">
            <p className="text-[10px] font-medium text-rose-300">Competitors</p>
            <p className="font-mono text-sm font-bold text-slate-100">
              {counts.competitors}
            </p>
          </div>
          <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-1.5 text-center">
            <p className="text-[10px] font-medium text-emerald-300">Anchors</p>
            <p className="font-mono text-sm font-bold text-slate-100">
              {counts.demand_anchors}
            </p>
          </div>
          <div className="rounded-lg border border-cyan-500/25 bg-cyan-500/10 px-2.5 py-1.5 text-center">
            <p className="text-[10px] font-medium text-cyan-300">
              Complementary
            </p>
            <p className="font-mono text-sm font-bold text-slate-100">
              {counts.complementary}
            </p>
          </div>
        </div>
      </section>

      {/* Risk Flags Strip */}
      {scoring.risk_flags?.length > 0 && (
        <section
          aria-label="Site risk flags"
          className="flex flex-wrap gap-1.5 rounded-xl border border-slate-800/90 bg-slate-950/75 p-3"
        >
          {scoring.risk_flags.map((flag) => {
            const meta = RISK_FLAG_STYLES[flag] || {
              label: flag.replace(/_/g, ' '),
              cls: 'border-amber-500/35 bg-amber-500/10 text-amber-300',
            }
            return (
              <span
                key={flag}
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${meta.cls}`}
              >
                <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
                <span>{meta.label}</span>
              </span>
            )
          })}
        </section>
      )}

      {/* 4-Factor Explainable Breakdown */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold text-slate-100">
            4-Factor Explainable Breakdown
          </h3>
          <span className="text-[10px] text-slate-400">
            Sub-score • Contribution
          </span>
        </div>

        <div className="space-y-2.5">
          {factors.map((factor) => (
            <div key={factor.key}>
              <div className="mb-1 flex items-center justify-between gap-2 text-xs">
                <span className="font-medium text-slate-200">
                  {factor.label}
                </span>
                <div className="flex items-center gap-2 font-mono text-[11px]">
                  <span className="text-slate-400">
                    {factor.score.toFixed(1)}/100
                  </span>
                  <span className="font-semibold text-emerald-300">
                    +{factor.pts.toFixed(1)} pts
                  </span>
                </div>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className={`h-full rounded-full bg-gradient-to-r ${factor.barCls} transition-all duration-300`}
                  style={{ width: `${Math.min(100, Math.max(0, factor.score))}%` }}
                />
              </div>
            </div>
          ))}
        </div>

        {breakdown.cannibalization_count > 0 && (
          <p className="mt-2.5 rounded-lg border border-rose-500/25 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-200">
            Cannibalization penalty: -{breakdown.cannibalization_penalty} pts
            applied to headroom ({breakdown.cannibalization_count} direct
            competitor{breakdown.cannibalization_count > 1 ? 's' : ''} within
            200m).
          </p>
        )}
      </section>

      {/* Cluster & Decay Dynamics */}
      {clusterDynamics && (
        <section
          aria-label="Cluster and decay dynamics"
          className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <Layers
                className="h-3.5 w-3.5 text-teal-400"
                aria-hidden="true"
              />
              <h3 className="text-xs font-semibold text-slate-100">
                Cluster & Decay Dynamics
              </h3>
            </div>

            <span
              className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${clusterMeta.cls}`}
            >
              {clusterMeta.label}
            </span>
          </div>

          <div className="mt-2 flex flex-wrap gap-1.5">
            {clusterDynamics.agglomeration_bonus > 0 && (
              <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] font-medium text-emerald-300">
                +{clusterDynamics.agglomeration_bonus.toFixed(1)} pts Agglomeration Lift
              </span>
            )}

            {clusterDynamics.cannibalization_penalty > 0 && (
              <span className="rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 font-mono text-[10px] font-medium text-rose-300">
                -{clusterDynamics.cannibalization_penalty.toFixed(1)} pts Cannibalization Penalty
              </span>
            )}

            <span className="rounded-md border border-slate-700/80 bg-slate-900 px-2 py-0.5 text-[10px] font-medium text-slate-300">
              {decayLabel}
              {categoryProfile?.decay_lambdas
                ? ` (λ=${categoryProfile.decay_lambdas.demand.toFixed(1)})`
                : ''}
            </span>
          </div>

          <p className="mt-2 text-[11px] leading-relaxed text-slate-300">
            {clusterDynamics.explanation}
          </p>
        </section>
      )}

      {/* Interactive Scoring Weight Sliders */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setIsWeightsOpen((prev) => !prev)}
            aria-expanded={isWeightsOpen}
            className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-100 transition hover:text-emerald-300 focus:outline-none"
          >
            <SlidersHorizontal
              className="h-3.5 w-3.5 text-emerald-400"
              aria-hidden="true"
            />
            <span>Tune Model Weights</span>
          </button>

          <button
            type="button"
            onClick={onResetWeights}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-800 bg-slate-900 px-2 py-1 text-[10px] font-medium text-slate-300 transition hover:border-slate-700 hover:text-emerald-300"
          >
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            <span>Reset to Category Defaults</span>
          </button>
        </div>

        {isWeightsOpen && (
          <div className="mt-3 space-y-2.5 border-t border-slate-800/80 pt-3">
            {WEIGHT_CONTROLS.map(({ key, label }) => {
              const rawVal = safeWeights[key]
              const normPct = Math.round((normWeights[key] || 0) * 100)
              return (
                <label key={key} className="block">
                  <div className="mb-1 flex items-center justify-between text-[11px]">
                    <span className="text-slate-300">{label}</span>
                    <span className="font-mono text-teal-300">
                      {rawVal.toFixed(2)} ({normPct}%)
                    </span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    value={rawVal}
                    onChange={(event) => {
                      const nextValue = Number(event.target.value)
                      const nextWeights = { ...safeWeights, [key]: nextValue }
                      const sum =
                        nextWeights.demand +
                        nextWeights.competition +
                        nextWeights.synergy +
                        nextWeights.accessibility
                      if (sum <= 0) return
                      onWeightsChange(nextWeights)
                    }}
                    className="h-1.5 w-full cursor-pointer accent-emerald-400"
                  />
                </label>
              )
            })}
          </div>
        )}
      </section>

      {/* 4-Quadrant Directional Gap Compass */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <Compass
              className="h-3.5 w-3.5 text-emerald-400"
              aria-hidden="true"
            />
            <h3 className="text-xs font-semibold text-slate-100">
              4-Quadrant Directional Gap Compass
            </h3>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
            <Sparkles className="h-2.5 w-2.5" aria-hidden="true" />
            Best: {scoring.recommended_micro_direction}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          {COMPASS_ORDER.map((dir) => {
            const q = scoring.quadrants[dir]
            if (!q) return null
            const isBest = scoring.recommended_micro_direction === dir
            return (
              <div
                key={dir}
                className={`rounded-lg border p-2.5 ${
                  isBest
                    ? 'border-emerald-500/55 bg-emerald-500/10 ring-1 ring-emerald-500/25'
                    : 'border-slate-800 bg-slate-900/65'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span
                    className={`font-mono text-xs font-bold ${
                      isBest ? 'text-emerald-300' : 'text-slate-200'
                    }`}
                  >
                    {dir}
                  </span>
                  <span className="font-mono text-xs font-semibold text-teal-300">
                    {q.net_opportunity_index}
                  </span>
                </div>
                <div className="mt-1.5 flex items-center justify-between text-[10px] text-slate-400">
                  <span>Anchors: {q.demand_anchors}</span>
                  <span>Rivals: {q.competitors}</span>
                </div>
              </div>
            )
          })}
        </div>

        <p className="mt-2.5 text-[11px] leading-relaxed text-slate-400">
          {scoring.micro_direction_rationale}
        </p>
      </section>

      {/* Commercial Rent: Model Estimate vs. User-Quoted Override */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <Building2
              className="h-4 w-4 text-teal-400"
              aria-hidden="true"
            />
            <div>
              <h3 className="text-xs font-semibold text-slate-100">
                Commercial Rent
              </h3>
              <p className="text-[10px] text-slate-400">{rent.city_tier}</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-1">
            {rent.source === 'user_quoted' ? (
              <>
                <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                  User Quoted
                </span>
                {rent.delta_vs_estimate_pct != null && (
                  <span
                    className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold ${
                      rent.delta_vs_estimate_pct > 0
                        ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
                        : rent.delta_vs_estimate_pct < 0
                          ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                          : 'border-slate-600 bg-slate-800 text-slate-300'
                    }`}
                  >
                    {rent.delta_vs_estimate_pct > 0 ? '+' : ''}
                    {rent.delta_vs_estimate_pct}% vs est.
                  </span>
                )}
              </>
            ) : (
              <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-300">
                Model Estimate
              </span>
            )}
          </div>
        </div>

        <div className="mt-2.5 flex flex-wrap items-baseline justify-between gap-2 border-t border-slate-800/70 pt-2.5">
          {rent.source === 'user_quoted' ? (
            <>
              <span className="text-xs text-emerald-300">
                Quoted: ₹{rent.effective_rent_inr_sqft}/sq.ft/mo
              </span>
              <span className="text-[11px] text-slate-400">
                Model est.: ₹{rent.mid}/sq.ft/mo (₹{rent.min}–₹{rent.max})
              </span>
            </>
          ) : (
            <>
              <span className="text-xs text-slate-400">
                ₹{rent.min} – ₹{rent.max} /sq.ft/mo
              </span>
              <span className="text-sm font-bold text-emerald-300">
                Mid: ₹{rent.mid}/sq.ft/mo
              </span>
            </>
          )}
        </div>

        {rent.disclaimer && (
          <p
            className={`mt-2 rounded-lg border px-2.5 py-1.5 text-[11px] leading-relaxed ${
              rent.source === 'user_quoted'
                ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-200'
                : 'border-amber-500/25 bg-amber-500/10 text-amber-200'
            }`}
          >
            {rent.disclaimer}
          </p>
        )}

        <form
          onSubmit={(event) => {
            event.preventDefault()
            const parsed = Number.parseFloat(rentInput)
            if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 5000) return
            setRentDraft(null)
            onApplyUserRent?.(parsed)
          }}
          className="mt-2.5 flex flex-wrap items-center gap-1.5"
        >
          <input
            type="number"
            min="1"
            max="5000"
            step="0.5"
            value={rentInput}
            onChange={(event) => setRentDraft(event.target.value)}
            placeholder="Enter actual rent ₹/sq.ft/mo"
            aria-label="Actual quoted rent in INR per sq.ft per month"
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
          />
          <button
            type="submit"
            disabled={
              !Number.isFinite(Number.parseFloat(rentInput)) ||
              Number.parseFloat(rentInput) <= 0 ||
              Number.parseFloat(rentInput) > 5000
            }
            className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-lg bg-emerald-500 px-2.5 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <span>Apply</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setRentDraft(null)
              onResetUserRent?.()
            }}
            disabled={rent.source !== 'user_quoted' && !userRentInrSqft}
            className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-600 hover:text-emerald-300 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <span>Reset to Estimate</span>
          </button>
        </form>
      </section>
    </div>
  )
}

function SiteErrorCard({ error, onRetryScan, canRetry, compact = false }) {
  const isOffline = error?.code === 'BACKEND_OFFLINE'

  return (
    <div
      role="alert"
      className={`rounded-xl border border-rose-500/35 bg-rose-950/20 ${
        compact ? 'p-3' : 'p-5'
      }`}
    >
      <div className="flex items-start gap-2.5">
        <ShieldAlert
          className="mt-0.5 h-4 w-4 shrink-0 text-rose-400"
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-rose-200">
            {isOffline ? 'FastAPI Backend Offline' : 'Spatial Scan Unavailable'}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-slate-300">
            {error?.message || 'Unable to scan OpenStreetMap POIs right now.'}
          </p>
          {isOffline && (
            <p className="mt-1.5 font-mono text-[11px] text-slate-400">
              Start backend: uvicorn app.main:app --reload (in backend/)
            </p>
          )}
          {canRetry && (
            <button
              type="button"
              onClick={onRetryScan}
              className="mt-3 inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-100 transition hover:bg-rose-500/25"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry Scan</span>
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

function SiteScoreSkeleton({ targetCoords }) {
  return (
    <div
      aria-label="Scanning spatial viability"
      className="animate-pulse space-y-3"
    >
      <div className="rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5">
        <div className="flex items-center justify-between">
          <div className="h-3 w-36 rounded bg-slate-800" />
          <div className="h-5 w-20 rounded-full bg-slate-800" />
        </div>
        <div className="mt-3 h-8 w-28 rounded bg-slate-800" />
        {targetCoords && (
          <p className="mt-2 font-mono text-[11px] text-emerald-400/80">
            Scanning {targetCoords.lat.toFixed(4)}°, {targetCoords.lng.toFixed(4)}°...
          </p>
        )}
        <div className="mt-3 grid grid-cols-3 gap-2">
          <div className="h-11 rounded-lg bg-slate-900" />
          <div className="h-11 rounded-lg bg-slate-900" />
          <div className="h-11 rounded-lg bg-slate-900" />
        </div>
      </div>

      <div className="space-y-2.5 rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5">
        <div className="h-3 w-40 rounded bg-slate-800" />
        <div className="h-2.5 w-full rounded bg-slate-800" />
        <div className="h-2.5 w-full rounded bg-slate-800" />
        <div className="h-2.5 w-full rounded bg-slate-800" />
        <div className="h-2.5 w-full rounded bg-slate-800" />
      </div>

      <div className="grid grid-cols-2 gap-2 rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5">
        <div className="h-14 rounded-lg bg-slate-900" />
        <div className="h-14 rounded-lg bg-slate-900" />
        <div className="h-14 rounded-lg bg-slate-900" />
        <div className="h-14 rounded-lg bg-slate-900" />
      </div>
    </div>
  )
}
