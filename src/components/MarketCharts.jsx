import { Building2, MapPin, Rocket, Sparkles, TrendingUp } from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

const SECTOR_BAR_COLORS = [
  '#10b981',
  '#14b8a6',
  '#059669',
  '#0d9488',
  '#2dd4bf',
]

/**
 * Interactive Recharts market analytics suite tailored for Locentis's 35% sidebar.
 *
 * @param {object} props
 * @param {object} props.cityData - Resolved city intelligence object.
 * @param {object | null} [props.focusedHotspot=null] - Hotspot currently focused on the map.
 * @param {(hotspot: object) => void} [props.onSelectHotspot] - Flies map & opens popup for a hotspot.
 */
export default function MarketCharts({
  cityData,
  focusedHotspot = null,
  onSelectHotspot,
}) {
  const rankedHotspots = [...(cityData?.hotspots || [])].sort(
    (a, b) => b.opportunityScore - a.opportunityScore,
  )

  return (
    <div className="flex flex-col gap-3.5">
      {/* City Market Snapshot Strip */}
      <div
        aria-label="City market snapshot"
        className="grid grid-cols-2 gap-2.5"
      >
        <div className="flex items-center gap-2.5 rounded-xl border border-slate-800/90 bg-slate-950/75 px-3 py-2.5">
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-emerald-500/25 bg-emerald-500/10 text-emerald-400">
            <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="truncate text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Avg Commercial Rent
            </p>
            <p className="truncate text-xs font-semibold text-slate-100">
              {cityData.metrics.avgCommercialRent}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5 rounded-xl border border-slate-800/90 bg-slate-950/75 px-3 py-2.5">
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-teal-500/25 bg-teal-500/10 text-teal-400">
            <Rocket className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="truncate text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Startup Density
            </p>
            <p className="truncate text-xs font-semibold text-teal-300">
              {cityData.metrics.startupDensity}
            </p>
          </div>
        </div>
      </div>

      {/* Chart 1: 6-Month Demand & New Ventures Trend */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold text-slate-100">
              6-Month Demand &amp; New Ventures
            </h3>
            <p className="text-[11px] text-slate-400">
              Consumer momentum vs. monthly launches
            </p>
          </div>
          <div className="flex items-center gap-3 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              Demand
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-cyan-400" />
              Ventures
            </span>
          </div>
        </div>

        <div className="w-full min-w-0">
          <ResponsiveContainer width="100%" height={200}>
            <AreaChart
              data={cityData.monthlyTrend}
              margin={{ top: 8, right: 2, left: -8, bottom: 0 }}
            >
              <defs>
                <linearGradient
                  id="locentisDemandGradient"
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
                dataKey="month"
                stroke="#475569"
                tick={{ fill: '#94a3b8', fontSize: 11 }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                yAxisId="demand"
                domain={[50, 100]}
                stroke="#475569"
                tick={{ fill: '#94a3b8', fontSize: 10 }}
                tickLine={false}
                axisLine={false}
                width={32}
              />
              <YAxis
                yAxisId="ventures"
                orientation="right"
                stroke="#475569"
                tick={{ fill: '#67e8f9', fontSize: 10 }}
                tickLine={false}
                axisLine={false}
                width={32}
              />
              <Tooltip content={<TrendTooltip />} />
              <Area
                yAxisId="demand"
                type="monotone"
                dataKey="demandIndex"
                name="Demand Index"
                stroke="#10b981"
                strokeWidth={2}
                fillOpacity={1}
                fill="url(#locentisDemandGradient)"
                activeDot={{
                  r: 4,
                  fill: '#34d399',
                  stroke: '#020617',
                  strokeWidth: 2,
                }}
              />
              <Area
                yAxisId="ventures"
                type="monotone"
                dataKey="newBusinesses"
                name="New Ventures"
                stroke="#22d3ee"
                strokeWidth={2}
                fill="transparent"
                fillOpacity={0}
                dot={{ r: 2.5, fill: '#22d3ee', strokeWidth: 0 }}
                activeDot={{
                  r: 4,
                  fill: '#67e8f9',
                  stroke: '#020617',
                  strokeWidth: 2,
                }}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Chart 2: Sector Share & Growth Breakdown */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2 flex items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold text-slate-100">
              Sector Share &amp; Growth Breakdown
            </h3>
            <p className="text-[11px] text-slate-400">
              Commercial mix (%) and YoY category expansion
            </p>
          </div>
          <TrendingUp
            className="h-3.5 w-3.5 shrink-0 text-emerald-400"
            aria-hidden="true"
          />
        </div>

        <div className="w-full min-w-0">
          <ResponsiveContainer width="100%" height={210}>
            <BarChart
              layout="vertical"
              data={cityData.businessCategories}
              margin={{ top: 4, right: 16, left: 0, bottom: 0 }}
            >
              <CartesianGrid
                stroke="#1e293b"
                strokeDasharray="3 3"
                horizontal={false}
              />
              <XAxis
                type="number"
                domain={[0, 'dataMax + 6']}
                tickFormatter={(value) => `${value}%`}
                stroke="#475569"
                tick={{ fill: '#94a3b8', fontSize: 10 }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                type="category"
                dataKey="name"
                width={108}
                stroke="#475569"
                tick={{ fill: '#cbd5e1', fontSize: 11 }}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                content={<SectorTooltip />}
                cursor={{ fill: 'rgba(15, 23, 42, 0.55)' }}
              />
              <Bar dataKey="share" radius={[0, 6, 6, 0]} barSize={16}>
                {cityData.businessCategories.map((entry, index) => (
                  <Cell
                    key={entry.name}
                    fill={SECTOR_BAR_COLORS[index % SECTOR_BAR_COLORS.length]}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-slate-800/70 pt-2.5">
          {cityData.businessCategories.map((category) => (
            <span
              key={category.name}
              className="inline-flex items-center gap-1 rounded-md border border-slate-800 bg-slate-900/80 px-2 py-0.5 text-[10px] text-slate-300"
            >
              <span className="truncate">{category.name}</span>
              <span className="font-semibold text-emerald-400">
                +{category.growth}%
              </span>
            </span>
          ))}
        </div>
      </section>

      {/* Chart 3: Top Commercial Hotspots Ranking (Interactive) */}
      <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold text-slate-100">
              Top Commercial Hotspots
            </h3>
            <p className="text-[11px] text-slate-400">
              Click any neighborhood to zoom &amp; inspect on map
            </p>
          </div>
          <Sparkles
            className="h-3.5 w-3.5 shrink-0 text-teal-400"
            aria-hidden="true"
          />
        </div>

        <div className="space-y-2">
          {rankedHotspots.map((hotspot, index) => {
            const isFocused = focusedHotspot?.name === hotspot.name
            return (
              <button
                key={hotspot.name}
                type="button"
                onClick={() => onSelectHotspot?.(hotspot)}
                aria-pressed={isFocused}
                className={`w-full cursor-pointer rounded-xl border p-2.5 text-left transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                  isFocused
                    ? 'border-emerald-500/60 bg-emerald-500/10 ring-1 ring-emerald-500/30'
                    : 'border-slate-800/80 bg-slate-900/60 hover:border-slate-700 hover:bg-slate-900'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="inline-flex h-4 min-w-[1.25rem] items-center justify-center rounded bg-slate-800 px-1 font-mono text-[10px] font-semibold text-emerald-300">
                        #{index + 1}
                      </span>
                      <span className="truncate text-xs font-medium text-slate-100">
                        {hotspot.name}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-1.5">
                      <MapPin
                        className="h-3 w-3 shrink-0 text-teal-400"
                        aria-hidden="true"
                      />
                      <span className="truncate text-[10px] font-medium text-teal-300">
                        {hotspot.category}
                      </span>
                    </div>
                  </div>

                  <span className="shrink-0 font-mono text-xs font-semibold text-emerald-300">
                    {hotspot.opportunityScore}/100
                  </span>
                </div>

                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-teal-400 transition-all duration-300"
                    style={{ width: `${hotspot.opportunityScore}%` }}
                  />
                </div>
              </button>
            )
          })}
        </div>
      </section>
    </div>
  )
}

function TrendTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null

  const demandPoint = payload.find((item) => item.dataKey === 'demandIndex')
  const venturesPoint = payload.find((item) => item.dataKey === 'newBusinesses')

  return (
    <div className="rounded-xl border border-slate-700/80 bg-slate-950/95 px-3 py-2 text-xs shadow-xl backdrop-blur-md">
      <p className="mb-1 font-semibold text-slate-100">{label}</p>
      {demandPoint && (
        <div className="flex items-center justify-between gap-4 text-slate-300">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            Demand Index
          </span>
          <span className="font-mono font-semibold text-emerald-300">
            {demandPoint.value}
          </span>
        </div>
      )}
      {venturesPoint && (
        <div className="mt-0.5 flex items-center justify-between gap-4 text-slate-300">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-cyan-400" />
            New Ventures
          </span>
          <span className="font-mono font-semibold text-cyan-300">
            {venturesPoint.value}
          </span>
        </div>
      )}
    </div>
  )
}

function SectorTooltip({ active, payload }) {
  if (!active || !payload?.length) return null

  const item = payload[0]?.payload
  if (!item) return null

  return (
    <div className="rounded-xl border border-slate-700/80 bg-slate-950/95 px-3 py-2 text-xs shadow-xl backdrop-blur-md">
      <p className="font-semibold text-slate-100">{item.name}</p>
      <div className="mt-1 flex items-center justify-between gap-4 text-slate-300">
        <span>Market Share</span>
        <span className="font-mono font-semibold text-slate-100">
          {item.share}%
        </span>
      </div>
      <div className="mt-0.5 flex items-center justify-between gap-4 text-slate-300">
        <span>YoY Growth</span>
        <span className="font-mono font-semibold text-emerald-400">
          +{item.growth}%
        </span>
      </div>
    </div>
  )
}
