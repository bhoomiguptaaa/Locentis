import { useEffect, useState } from 'react'
import {
  GitCompareArrows,
  MapPin,
  Sparkles,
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
import { CITIES_DATA } from '../data/citiesData.js'

function resolveInitialPair(initialCityName) {
  const matched = CITIES_DATA.find(
    (city) => city.name.toLowerCase() === initialCityName?.toLowerCase(),
  )
  const cityA = matched ? matched.name : 'Bengaluru'
  const cityB = cityA === 'Pune' ? 'Mumbai' : 'Pune'
  return { cityA, cityB }
}

function parseGrowthValue(growthStr) {
  const num = Number.parseFloat(String(growthStr).replace(/[^\d.-]/g, ''))
  return Number.isFinite(num) ? num : 0
}

function parseRentValue(rentStr) {
  const num = Number.parseFloat(String(rentStr).replace(/[^\d.]/g, ''))
  return Number.isFinite(num) ? num : 0
}

function getTopHotspot(city) {
  return [...(city.hotspots || [])].sort(
    (a, b) => b.opportunityScore - a.opportunityScore,
  )[0]
}

function getLatestDemandIndex(city) {
  const trend = city.monthlyTrend || []
  return trend.length > 0 ? trend[trend.length - 1].demandIndex : 0
}

function getNumericWinner(valA, valB, { lowerIsBetter = false } = {}) {
  if (valA === valB) return 'tie'
  if (lowerIsBetter) {
    return valA < valB ? 'A' : 'B'
  }
  return valA > valB ? 'A' : 'B'
}

function buildComparisonVerdict(cityA, cityB) {
  if (cityA.id === cityB.id) {
    const topSpot = getTopHotspot(cityA)
    return `${cityA.name} scores ${cityA.opportunityScore}/100 with ${cityA.metrics.marketGrowth} growth and ${cityA.metrics.avgCommercialRent} commercial rent. Select a different city in Slot B to compare side-by-side against ${topSpot?.name || cityA.name}.`
  }

  const scoreWinner =
    cityA.opportunityScore === cityB.opportunityScore
      ? parseGrowthValue(cityA.metrics.marketGrowth) >=
        parseGrowthValue(cityB.metrics.marketGrowth)
        ? cityA
        : cityB
      : cityA.opportunityScore > cityB.opportunityScore
        ? cityA
        : cityB
  const scoreRunner = scoreWinner.id === cityA.id ? cityB : cityA
  const leadHotspot = getTopHotspot(scoreWinner)

  const rentA = parseRentValue(cityA.metrics.avgCommercialRent)
  const rentB = parseRentValue(cityB.metrics.avgCommercialRent)

  let rentSentence = `Both ${cityA.name} and ${cityB.name} carry identical average commercial rents at ${cityA.metrics.avgCommercialRent}.`
  if (rentA !== rentB) {
    const cheaperCity = rentA < rentB ? cityA : cityB
    const pricierCity = rentA < rentB ? cityB : cityA
    const savings = Math.abs(rentA - rentB)
    rentSentence = `For cost efficiency, ${cheaperCity.name} (${cheaperCity.metrics.avgCommercialRent}) saves roughly ₹${savings}/sq.ft/mo over ${pricierCity.name} (${pricierCity.metrics.avgCommercialRent}).`
  }

  return `${scoreWinner.name} leads overall expansion opportunity (${scoreWinner.opportunityScore}/100 vs. ${scoreRunner.opportunityScore}/100), anchored by ${leadHotspot?.name || scoreWinner.name} and ${scoreWinner.metrics.marketGrowth} market growth. ${rentSentence}`
}

/**
 * Side-by-side Indian city comparison modal featuring a highlighted KPI matrix,
 * grouped Recharts benchmark chart, and smart expansion verdict.
 *
 * @param {object} props
 * @param {boolean} props.isOpen
 * @param {() => void} props.onClose
 * @param {string | undefined} [props.initialCityName]
 * @param {(cityName: string) => void} props.onSelectCity
 */
export default function CityCompareModal({
  isOpen,
  onClose,
  initialCityName,
  onSelectCity,
}) {
  const [{ cityA, cityB }] = useState(() => resolveInitialPair(initialCityName))
  const [cityAName, setCityAName] = useState(cityA)
  const [cityBName, setCityBName] = useState(cityB)

  useEffect(() => {
    if (!isOpen) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const cityAData =
    CITIES_DATA.find((city) => city.name === cityAName) || CITIES_DATA[0]
  const cityBData =
    CITIES_DATA.find((city) => city.name === cityBName) || CITIES_DATA[4]

  const topHotspotA = getTopHotspot(cityAData)
  const topHotspotB = getTopHotspot(cityBData)

  const growthA = parseGrowthValue(cityAData.metrics.marketGrowth)
  const growthB = parseGrowthValue(cityBData.metrics.marketGrowth)
  const rentA = parseRentValue(cityAData.metrics.avgCommercialRent)
  const rentB = parseRentValue(cityBData.metrics.avgCommercialRent)

  const rows = [
    {
      label: 'Opportunity Score',
      valA: `${cityAData.opportunityScore}/100`,
      valB: `${cityBData.opportunityScore}/100`,
      winner: getNumericWinner(
        cityAData.opportunityScore,
        cityBData.opportunityScore,
      ),
    },
    {
      label: 'Market Growth',
      valA: cityAData.metrics.marketGrowth,
      valB: cityBData.metrics.marketGrowth,
      winner: getNumericWinner(growthA, growthB),
    },
    {
      label: 'Foot Traffic Index',
      valA: `${cityAData.metrics.footTrafficIndex}/100`,
      valB: `${cityBData.metrics.footTrafficIndex}/100`,
      winner: getNumericWinner(
        cityAData.metrics.footTrafficIndex,
        cityBData.metrics.footTrafficIndex,
      ),
    },
    {
      label: 'Competition Level',
      valA: cityAData.metrics.competitionLevel,
      valB: cityBData.metrics.competitionLevel,
      winner: 'tie',
    },
    {
      label: 'Avg Commercial Rent (₹)',
      valA: cityAData.metrics.avgCommercialRent,
      valB: cityBData.metrics.avgCommercialRent,
      winner: getNumericWinner(rentA, rentB, { lowerIsBetter: true }),
    },
    {
      label: 'Startup Density',
      valA: cityAData.metrics.startupDensity,
      valB: cityBData.metrics.startupDensity,
      winner: 'tie',
    },
    {
      label: '#1 Hotspot',
      valA: topHotspotA
        ? `${topHotspotA.name} (${topHotspotA.opportunityScore}/100)`
        : '—',
      valB: topHotspotB
        ? `${topHotspotB.name} (${topHotspotB.opportunityScore}/100)`
        : '—',
      winner: getNumericWinner(
        topHotspotA?.opportunityScore || 0,
        topHotspotB?.opportunityScore || 0,
      ),
    },
  ]

  const chartData = [
    {
      metric: 'Opportunity Score',
      cityA: cityAData.opportunityScore,
      cityB: cityBData.opportunityScore,
    },
    {
      metric: 'Foot Traffic',
      cityA: cityAData.metrics.footTrafficIndex,
      cityB: cityBData.metrics.footTrafficIndex,
    },
    {
      metric: 'Demand Index',
      cityA: getLatestDemandIndex(cityAData),
      cityB: getLatestDemandIndex(cityBData),
    },
  ]

  const verdict = buildComparisonVerdict(cityAData, cityBData)

  const handleLoadCity = (cityName) => {
    onSelectCity(cityName)
    onClose()
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="compare-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-3 backdrop-blur-sm sm:p-6"
    >
      <div className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl shadow-black/70">
        {/* Modal Header */}
        <div className="sticky top-0 z-10 flex items-center justify-between gap-4 border-b border-slate-800 bg-slate-900/95 px-5 py-4 backdrop-blur-md">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/15 text-emerald-400">
              <GitCompareArrows className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <h2
                id="compare-modal-title"
                className="text-base font-semibold text-slate-100"
              >
                Indian City Comparison
              </h2>
              <p className="text-xs text-slate-400">
                Benchmark expansion opportunity, foot traffic, and INR lease costs
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close comparison modal"
            className="cursor-pointer rounded-xl border border-slate-800 bg-slate-950/70 p-2 text-slate-400 transition hover:border-slate-700 hover:text-slate-100 focus:ring-2 focus:ring-emerald-500/40 focus:outline-none"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="space-y-5 p-5">
          {/* City Selectors */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block rounded-xl border border-emerald-500/30 bg-slate-950/75 p-3">
              <span className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                <span className="h-2 w-2 rounded-full bg-emerald-400" />
                City A
              </span>
              <select
                value={cityAData.name}
                onChange={(event) => setCityAName(event.target.value)}
                aria-label="Select City A"
                className="w-full cursor-pointer rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm font-medium text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              >
                {CITIES_DATA.map((city) => (
                  <option key={city.id} value={city.name}>
                    {city.name}, India
                  </option>
                ))}
              </select>
            </label>

            <label className="block rounded-xl border border-cyan-500/30 bg-slate-950/75 p-3">
              <span className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
                <span className="h-2 w-2 rounded-full bg-cyan-400" />
                City B
              </span>
              <select
                value={cityBData.name}
                onChange={(event) => setCityBName(event.target.value)}
                aria-label="Select City B"
                className="w-full cursor-pointer rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm font-medium text-slate-100 focus:border-cyan-500/60 focus:outline-none"
              >
                {CITIES_DATA.map((city) => (
                  <option key={city.id} value={city.name}>
                    {city.name}, India
                  </option>
                ))}
              </select>
            </label>
          </div>

          {/* Side-by-Side KPI Comparison Table */}
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/75">
            <table className="w-full border-collapse text-left text-xs sm:text-sm">
              <thead>
                <tr className="border-b border-slate-800 bg-slate-950">
                  <th className="px-4 py-3 font-medium text-slate-400">
                    Metric
                  </th>
                  <th className="px-4 py-3 font-semibold text-emerald-300">
                    {cityAData.name}
                  </th>
                  <th className="px-4 py-3 font-semibold text-cyan-300">
                    {cityBData.name}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {rows.map((row) => (
                  <tr key={row.label} className="hover:bg-slate-900/40">
                    <td className="px-4 py-2.5 font-medium text-slate-300">
                      {row.label}
                    </td>
                    <td
                      className={`px-4 py-2.5 font-medium ${
                        row.winner === 'A'
                          ? 'text-emerald-300'
                          : 'text-slate-200'
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5">
                        <span>{row.valA}</span>
                        {row.winner === 'A' && (
                          <Trophy
                            className="h-3.5 w-3.5 shrink-0 text-emerald-400"
                            aria-label="Stronger metric"
                          />
                        )}
                      </span>
                    </td>
                    <td
                      className={`px-4 py-2.5 font-medium ${
                        row.winner === 'B'
                          ? 'text-emerald-300'
                          : 'text-slate-200'
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5">
                        <span>{row.valB}</span>
                        {row.winner === 'B' && (
                          <Trophy
                            className="h-3.5 w-3.5 shrink-0 text-emerald-400"
                            aria-label="Stronger metric"
                          />
                        )}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Compact Grouped Bar Chart */}
          <section className="rounded-xl border border-slate-800 bg-slate-950/75 p-4">
            <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-300">
              Core Index Benchmark (0–100)
            </h3>
            <div className="w-full min-w-0">
              <ResponsiveContainer width="100%" height={220}>
                <BarChart
                  data={chartData}
                  margin={{ top: 6, right: 12, left: -12, bottom: 0 }}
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
                    width={36}
                  />
                  <Tooltip
                    content={<CompareTooltip nameA={cityAData.name} nameB={cityBData.name} />}
                    cursor={{ fill: 'rgba(15, 23, 42, 0.55)' }}
                  />
                  <Legend
                    wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }}
                  />
                  <Bar
                    dataKey="cityA"
                    name={cityAData.name}
                    fill="#10b981"
                    radius={[6, 6, 0, 0]}
                    barSize={26}
                  />
                  <Bar
                    dataKey="cityB"
                    name={cityBData.name}
                    fill="#22d3ee"
                    radius={[6, 6, 0, 0]}
                    barSize={26}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* Smart Comparison Verdict + Map Actions */}
          <section className="rounded-xl border border-emerald-500/25 bg-emerald-950/15 p-4">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Smart Comparison Verdict</span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-200 sm:text-sm">
              {verdict}
            </p>

            <div className="mt-4 flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={() => handleLoadCity(cityAData.name)}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:from-emerald-400 hover:to-teal-400 focus:ring-2 focus:ring-emerald-400/50 focus:outline-none"
              >
                <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                <span>View {cityAData.name} on Map</span>
              </button>

              {cityBData.id !== cityAData.id && (
                <button
                  type="button"
                  onClick={() => handleLoadCity(cityBData.name)}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-2 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/25 focus:ring-2 focus:ring-cyan-400/50 focus:outline-none"
                >
                  <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>View {cityBData.name} on Map</span>
                </button>
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  )
}

function CompareTooltip({ active, payload, label, nameA, nameB }) {
  if (!active || !payload?.length) return null

  const pointA = payload.find((item) => item.dataKey === 'cityA')
  const pointB = payload.find((item) => item.dataKey === 'cityB')

  return (
    <div className="rounded-xl border border-slate-700/80 bg-slate-950/95 px-3 py-2 text-xs shadow-xl backdrop-blur-md">
      <p className="mb-1 font-semibold text-slate-100">{label}</p>
      {pointA && (
        <div className="flex items-center justify-between gap-4 text-slate-300">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            {nameA}
          </span>
          <span className="font-mono font-semibold text-emerald-300">
            {pointA.value}
          </span>
        </div>
      )}
      {pointB && (
        <div className="mt-0.5 flex items-center justify-between gap-4 text-slate-300">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-cyan-400" />
            {nameB}
          </span>
          <span className="font-mono font-semibold text-cyan-300">
            {pointB.value}
          </span>
        </div>
      )}
    </div>
  )
}
