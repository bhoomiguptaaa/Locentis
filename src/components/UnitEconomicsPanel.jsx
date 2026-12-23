import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  Calculator,
  IndianRupee,
  Loader2,
  RotateCcw,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { simulateUnitEconomics } from '../services/spatialApi.js'
import { CATEGORY_ECONOMICS_PRESETS } from '../constants/categories.js'

const VERDICT_META = {
  VIABLE: {
    label: 'VIABLE',
    badgeCls: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    boxCls: 'border-emerald-500/25 bg-emerald-950/15',
  },
  MARGINAL: {
    label: 'MARGINAL',
    badgeCls: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
    boxCls: 'border-amber-500/25 bg-amber-950/15',
  },
  HIGH_RENT_RISK: {
    label: 'HIGH RENT RISK',
    badgeCls: 'border-rose-500/40 bg-rose-500/15 text-rose-300',
    boxCls: 'border-rose-500/25 bg-rose-950/15',
  },
}

const RENT_HEALTH_BADGES = {
  healthy: {
    label: 'Healthy',
    cls: 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300',
  },
  tight: {
    label: 'Tight',
    cls: 'border-amber-500/35 bg-amber-500/15 text-amber-300',
  },
  high_risk: {
    label: 'High Risk',
    cls: 'border-rose-500/35 bg-rose-500/15 text-rose-300',
  },
}

function formatInr(amount) {
  const num = Number(amount || 0)
  const sign = num < 0 ? '-' : ''
  const abs = Math.abs(num)

  if (abs >= 10000000) {
    return `${sign}₹${(abs / 10000000).toFixed(2)} Cr`
  }
  if (abs >= 100000) {
    return `${sign}₹${(abs / 100000).toFixed(2)} L`
  }
  return `${sign}₹${Math.round(abs).toLocaleString('en-IN')}`
}

function formatShortInrAxis(value) {
  const num = Number(value || 0)
  if (num === 0) return '₹0'
  const sign = num < 0 ? '-' : ''
  const abs = Math.abs(num)
  if (abs >= 100000) {
    return `${sign}₹${(abs / 100000).toFixed(1)}L`
  }
  return `${sign}₹${Math.round(abs / 1000)}k`
}

function buildSiteBenchmarkInputs(siteAnalysis) {
  const category = siteAnalysis?.business_category || 'cafe_fnb'
  const preset =
    CATEGORY_ECONOMICS_PRESETS[category] || CATEGORY_ECONOMICS_PRESETS.cafe_fnb
  const rentEstimate = siteAnalysis?.scoring?.estimated_rent_inr_sqft
  const benchmarkRent =
    rentEstimate?.effective_rent_inr_sqft ?? rentEstimate?.mid ?? 115

  return {
    rent_per_sqft_inr: benchmarkRent,
    ...preset,
  }
}

/**
 * Interactive INR Unit-Economics & Break-Even ROI Simulator grounded in each
 * scanned Indian site's live LVI score, demand pull, headroom, and rent benchmark.
 *
 * Mounts keyed by site identity in InsightsPanel so benchmarks reset on new scans.
 *
 * @param {object} props
 * @param {object | null} props.siteAnalysis
 * @param {boolean} [props.isAnalyzingSite=false]
 */
export default function UnitEconomicsPanel({
  siteAnalysis,
  isAnalyzingSite = false,
  onSimulationUpdated,
  onApplyUserRent,
}) {
  const [inputs, setInputs] = useState(() =>
    buildSiteBenchmarkInputs(siteAnalysis),
  )
  const [simState, setSimState] = useState(null)
  const onSimulationUpdatedRef = useRef(onSimulationUpdated)

  useEffect(() => {
    onSimulationUpdatedRef.current = onSimulationUpdated
  }, [onSimulationUpdated])

  const rentEstimate = siteAnalysis?.scoring?.estimated_rent_inr_sqft
  const effectiveRent =
    rentEstimate?.effective_rent_inr_sqft ?? rentEstimate?.mid ?? null
  const rentSource = rentEstimate?.source || 'model_estimate'

  const subScores = siteAnalysis?.scoring?.factor_breakdown?.sub_scores
  const viabilityScore = siteAnalysis?.scoring?.viability_score ?? 65
  const demandPull = subScores?.demand_pull ?? 65
  const competitiveHeadroom = subScores?.competitive_headroom ?? 65
  const category = siteAnalysis?.business_category || 'cafe_fnb'

  const requestKey = siteAnalysis
    ? JSON.stringify({
        category,
        ...inputs,
        viabilityScore,
        demandPull,
        competitiveHeadroom,
      })
    : ''

  useEffect(() => {
    if (!siteAnalysis) return undefined

    const controller = new AbortController()
    const timerId = setTimeout(() => {
      simulateUnitEconomics(
        {
          business_category: category,
          rent_per_sqft_inr: inputs.rent_per_sqft_inr,
          area_sqft: inputs.area_sqft,
          avg_ticket_inr: inputs.avg_ticket_inr,
          gross_margin_pct: inputs.gross_margin_pct,
          monthly_fixed_opex_inr: inputs.monthly_fixed_opex_inr,
          setup_capex_inr: inputs.setup_capex_inr,
          viability_score: viabilityScore,
          demand_pull: demandPull,
          competitive_headroom: competitiveHeadroom,
        },
        { signal: controller.signal },
      )
        .then((data) => {
          if (controller.signal.aborted) return
          setSimState({ requestKey, data, error: null })
          onSimulationUpdatedRef.current?.(data)
        })
        .catch((error) => {
          if (error?.name === 'AbortError' || controller.signal.aborted) return
          setSimState((prev) => ({
            requestKey,
            data: prev?.data || null,
            error,
          }))
        })
    }, 200)

    return () => {
      clearTimeout(timerId)
      controller.abort()
    }
  }, [
    siteAnalysis,
    category,
    inputs,
    viabilityScore,
    demandPull,
    competitiveHeadroom,
    requestKey,
  ])

  if (!siteAnalysis) {
    return (
      <div className="flex flex-1 flex-col justify-center rounded-xl border border-dashed border-slate-800 bg-slate-950/60 p-5 text-center">
        <div className="mx-auto mb-3.5 flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
          {isAnalyzingSite ? (
            <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
          ) : (
            <Calculator className="h-5 w-5" aria-hidden="true" />
          )}
        </div>
        <h3 className="text-base font-semibold text-slate-100">
          {isAnalyzingSite
            ? 'Loading Site Benchmarks...'
            : 'INR Unit-Economics & ROI Simulator'}
        </h3>
        <p className="mt-2 text-xs leading-relaxed text-slate-400 sm:text-sm">
          {isAnalyzingSite
            ? 'Fetching live LVI viability and INR rent benchmarks for lease simulation.'
            : 'Pick an Indian Quick Hub or click anywhere on the map to simulate break-even orders, rent-to-revenue health, and 12-month payback ROI.'}
        </p>
      </div>
    )
  }

  const isSimulating = simState?.requestKey !== requestKey
  const simulation = simState?.data || null
  const simError = simState?.error || null

  const updateField = (key, value) => {
    setInputs((prev) => ({ ...prev, [key]: value }))
  }

  const handleReset = () => {
    setInputs(buildSiteBenchmarkInputs(siteAnalysis))
  }

  const rentSliderMax = Math.max(
    450,
    Math.ceil((siteAnalysis.scoring.estimated_rent_inr_sqft.mid * 2) / 10) * 10,
  )

  const sliderConfigs = [
    {
      key: 'rent_per_sqft_inr',
      label: 'Rent (₹/sq.ft/mo)',
      min: 25,
      max: rentSliderMax,
      step: 5,
      display: `₹${inputs.rent_per_sqft_inr}/sq.ft`,
    },
    {
      key: 'area_sqft',
      label: 'Store Area (sq.ft)',
      min: 250,
      max: 5000,
      step: 50,
      display: `${inputs.area_sqft.toLocaleString('en-IN')} sq.ft`,
    },
    {
      key: 'avg_ticket_inr',
      label: 'Avg Ticket (₹)',
      min: 100,
      max: 3000,
      step: 25,
      display: `₹${inputs.avg_ticket_inr.toLocaleString('en-IN')}`,
    },
    {
      key: 'gross_margin_pct',
      label: 'Gross Margin (%)',
      min: 15,
      max: 90,
      step: 1,
      display: `${inputs.gross_margin_pct}%`,
    },
    {
      key: 'monthly_fixed_opex_inr',
      label: 'Monthly Opex (₹)',
      min: 50000,
      max: 600000,
      step: 5000,
      display: formatInr(inputs.monthly_fixed_opex_inr),
    },
    {
      key: 'setup_capex_inr',
      label: 'Setup Capex (₹)',
      min: 500000,
      max: 10000000,
      step: 100000,
      display: formatInr(inputs.setup_capex_inr),
    },
  ]

  const verdictMeta = simulation
    ? VERDICT_META[simulation.financial_verdict] || VERDICT_META.MARGINAL
    : null
  const baseScenario = simulation?.scenarios?.base || null

  return (
    <div className="flex flex-col gap-3.5">
      {/* Interactive Sliders */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <IndianRupee
              className="h-3.5 w-3.5 text-emerald-400"
              aria-hidden="true"
            />
            <h3 className="text-xs font-semibold text-slate-100">
              Lease &amp; Unit Economics Levers
            </h3>
          </div>

          <button
            type="button"
            onClick={handleReset}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-800 bg-slate-900 px-2 py-1 text-[10px] font-medium text-slate-300 transition hover:border-slate-700 hover:text-emerald-300"
          >
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            <span>Reset to Site Benchmarks</span>
          </button>
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {sliderConfigs.map((cfg) => (
            <label
              key={cfg.key}
              className="block rounded-lg border border-slate-800/75 bg-slate-900/60 p-2.5"
            >
              <div className="mb-1 flex items-center justify-between gap-1 text-[11px]">
                <span className="truncate text-slate-300">{cfg.label}</span>
                <span className="shrink-0 font-mono font-semibold text-teal-300">
                  {cfg.display}
                </span>
              </div>
              <input
                type="range"
                min={cfg.min}
                max={cfg.max}
                step={cfg.step}
                value={inputs[cfg.key]}
                onChange={(event) =>
                  updateField(cfg.key, Number(event.target.value))
                }
                className="h-1.5 w-full cursor-pointer accent-emerald-400"
              />
              {cfg.key === 'rent_per_sqft_inr' && (
                <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1.5">
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                      rentSource === 'user_quoted'
                        ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                        : 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                    }`}
                  >
                    {rentSource === 'user_quoted' ? 'Quoted Rent' : 'Model Estimate'}
                  </span>
                  {onApplyUserRent &&
                    effectiveRent != null &&
                    inputs.rent_per_sqft_inr !== effectiveRent && (
                      <button
                        type="button"
                        onClick={() =>
                          onApplyUserRent(inputs.rent_per_sqft_inr)
                        }
                        className="inline-flex cursor-pointer items-center rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300 transition hover:bg-emerald-500/20"
                      >
                        Apply to Site Score &amp; AI
                      </button>
                    )}
                </div>
              )}
            </label>
          ))}
        </div>
      </section>

      {simError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-500/35 bg-rose-950/20 p-3 text-xs text-rose-200"
        >
          <AlertTriangle
            className="mt-0.5 h-4 w-4 shrink-0 text-rose-400"
            aria-hidden="true"
          />
          <span>
            {simError.message || 'Unable to run unit-economics simulation.'}
          </span>
        </div>
      )}

      {!simulation ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-slate-800/90 bg-slate-950/75 p-6 text-xs text-slate-400">
          <Loader2
            className="h-4 w-4 animate-spin text-emerald-400"
            aria-hidden="true"
          />
          <span>Simulating break-even &amp; 12-month cash flow...</span>
        </div>
      ) : (
        <>
          {/* Executive Financial Strip */}
          <section
            className={`rounded-xl border p-3.5 ${verdictMeta.boxCls}`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldCheck
                  className="h-4 w-4 text-emerald-400"
                  aria-hidden="true"
                />
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wide ${verdictMeta.badgeCls}`}
                >
                  {verdictMeta.label}
                </span>
              </div>

              {isSimulating && (
                <span className="inline-flex items-center gap-1 text-[10px] text-slate-400">
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                  Updating...
                </span>
              )}
            </div>

            <p className="mt-2 text-xs leading-relaxed text-slate-200">
              {simulation.verdict_reason}
            </p>

            <div className="mt-3 grid grid-cols-2 gap-2">
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/80 p-2.5">
                <p className="text-[10px] text-slate-400">Break-Even Orders</p>
                <p className="mt-0.5 font-mono text-sm font-bold text-slate-100">
                  {simulation.break_even_orders_per_day} / day
                </p>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/80 p-2.5">
                <p className="text-[10px] text-slate-400">Monthly Rent</p>
                <p className="mt-0.5 font-mono text-sm font-bold text-slate-100">
                  {formatInr(simulation.monthly_rent_inr)}
                </p>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/80 p-2.5">
                <p className="text-[10px] text-slate-400">Base Rent / Rev</p>
                <p className="mt-0.5 font-mono text-sm font-bold text-teal-300">
                  {baseScenario.rent_to_revenue_pct}%
                </p>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/80 p-2.5">
                <p className="text-[10px] text-slate-400">Payback Period</p>
                <p className="mt-0.5 font-mono text-sm font-bold text-emerald-300">
                  {baseScenario.payback_months !== null
                    ? `${baseScenario.payback_months} mo`
                    : 'No Payback'}
                </p>
              </div>
            </div>
          </section>

          {/* 3-Scenario Stress-Test Cards */}
          <section className="space-y-2">
            <div className="flex items-center justify-between px-0.5">
              <h3 className="text-xs font-semibold text-slate-100">
                3-Scenario Demand Stress Test
              </h3>
              <span className="text-[10px] text-slate-400">
                Grounded in LVI {viabilityScore.toFixed(1)}
              </span>
            </div>

            <div className="grid grid-cols-1 gap-2">
              {['conservative', 'base', 'optimistic'].map((key) => {
                const scenario = simulation.scenarios[key]
                const health =
                  RENT_HEALTH_BADGES[scenario.rent_health] ||
                  RENT_HEALTH_BADGES.tight
                const isNetPositive = scenario.monthly_net_profit_inr > 0
                return (
                  <div
                    key={key}
                    className={`rounded-xl border p-3 ${
                      key === 'base'
                        ? 'border-emerald-500/35 bg-slate-950/90'
                        : 'border-slate-800/90 bg-slate-950/70'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-semibold capitalize text-slate-100">
                          {scenario.name}
                        </span>
                        <span className="font-mono text-[11px] text-slate-400">
                          {scenario.projected_daily_orders} orders/day
                        </span>
                      </div>

                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${health.cls}`}
                      >
                        Rent {scenario.rent_to_revenue_pct}% • {health.label}
                      </span>
                    </div>

                    <div className="mt-2 grid grid-cols-3 gap-2 border-t border-slate-800/70 pt-2 text-[11px]">
                      <div>
                        <span className="block text-[10px] text-slate-500">
                          Revenue/mo
                        </span>
                        <span className="font-mono font-semibold text-slate-200">
                          {formatInr(scenario.monthly_revenue_inr)}
                        </span>
                      </div>
                      <div>
                        <span className="block text-[10px] text-slate-500">
                          Net Profit/mo
                        </span>
                        <span
                          className={`font-mono font-semibold ${
                            isNetPositive ? 'text-emerald-300' : 'text-rose-300'
                          }`}
                        >
                          {formatInr(scenario.monthly_net_profit_inr)}
                        </span>
                      </div>
                      <div>
                        <span className="block text-[10px] text-slate-500">
                          Payback
                        </span>
                        <span className="font-mono font-semibold text-teal-300">
                          {scenario.payback_months !== null
                            ? `${scenario.payback_months} mo`
                            : 'Negative'}
                        </span>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </section>

          {/* 12-Month Cumulative Cash-Flow Curve */}
          <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
            <div className="mb-2 flex items-center justify-between gap-2">
              <div>
                <h3 className="text-xs font-semibold text-slate-100">
                  12-Month Cumulative Cash Flow (Base)
                </h3>
                <p className="text-[11px] text-slate-400">
                  60% / 80% / 95% launch ramp from -{formatInr(inputs.setup_capex_inr)} capex
                </p>
              </div>
              <TrendingUp
                className="h-3.5 w-3.5 shrink-0 text-emerald-400"
                aria-hidden="true"
              />
            </div>

            <div className="w-full min-w-0">
              <ResponsiveContainer width="100%" height={210}>
                <AreaChart
                  data={simulation.cashflow_12m}
                  margin={{ top: 8, right: 8, left: 2, bottom: 0 }}
                >
                  <defs>
                    <linearGradient
                      id="locentisCashflowGrad"
                      x1="0"
                      y1="0"
                      x2="0"
                      y2="1"
                    >
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.38} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    stroke="#1e293b"
                    strokeDasharray="3 3"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="label"
                    stroke="#475569"
                    tick={{ fill: '#94a3b8', fontSize: 10 }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <YAxis
                    stroke="#475569"
                    tickFormatter={formatShortInrAxis}
                    tick={{ fill: '#94a3b8', fontSize: 10 }}
                    tickLine={false}
                    axisLine={false}
                    width={46}
                  />
                  <ReferenceLine
                    y={0}
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    strokeWidth={1.5}
                  />
                  <Tooltip content={<CashflowTooltip />} />
                  <Area
                    type="monotone"
                    dataKey="cumulative_net_inr"
                    stroke="#10b981"
                    strokeWidth={2}
                    fillOpacity={1}
                    fill="url(#locentisCashflowGrad)"
                    activeDot={{
                      r: 4,
                      fill: '#34d399',
                      stroke: '#020617',
                      strokeWidth: 2,
                    }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </section>
        </>
      )}
    </div>
  )
}

function CashflowTooltip({ active, payload }) {
  if (!active || !payload?.length) return null

  const point = payload[0]?.payload
  if (!point) return null

  return (
    <div className="rounded-xl border border-slate-700/80 bg-slate-950/95 px-3 py-2 text-xs shadow-xl backdrop-blur-md">
      <p className="mb-1 font-semibold text-slate-100">Month {point.month}</p>
      <div className="flex items-center justify-between gap-4 text-slate-300">
        <span>Monthly Net</span>
        <span
          className={`font-mono font-semibold ${
            point.monthly_net_inr >= 0 ? 'text-emerald-300' : 'text-rose-300'
          }`}
        >
          {formatInr(point.monthly_net_inr)}
        </span>
      </div>
      <div className="mt-0.5 flex items-center justify-between gap-4 text-slate-300">
        <span>Cumulative</span>
        <span
          className={`font-mono font-semibold ${
            point.cumulative_net_inr >= 0 ? 'text-teal-300' : 'text-amber-300'
          }`}
        >
          {formatInr(point.cumulative_net_inr)}
        </span>
      </div>
    </div>
  )
}
