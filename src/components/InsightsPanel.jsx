import { useEffect, useRef, useState } from 'react'
import {
  BarChart3,
  Check,
  Compass,
  Download,
  Footprints,
  LineChart,
  MapPin,
  ShieldAlert,
  Sparkles,
  Target,
  TrendingUp,
} from 'lucide-react'
import { exportCityReport } from '../utils/exportReport.js'
import AiInsights from './AiInsights.jsx'
import MarketCharts from './MarketCharts.jsx'

const TABS = [
  { id: 'insights', label: 'AI Insights', icon: Sparkles },
  { id: 'charts', label: 'Market Charts', icon: BarChart3 },
]

/**
 * Right-hand executive insights sidebar displaying City Overview KPI cards,
 * executive report export, AI Insights, and interactive Market Charts tabs.
 *
 * @param {object} props
 * @param {'insights' | 'charts'} props.activeTab - Currently active sidebar tab id.
 * @param {(tabId: 'insights' | 'charts') => void} props.onTabChange - Switches active tab.
 * @param {object | null} props.cityData - Resolved city intelligence object from dataService.
 * @param {object | null} [props.focusedHotspot=null] - Currently focused hotspot synced with map.
 * @param {(hotspot: object | null) => void} [props.onSelectHotspot] - Selects/clears hotspot focus.
 */
export default function InsightsPanel({
  activeTab,
  onTabChange,
  cityData,
  focusedHotspot = null,
  onSelectHotspot,
}) {
  const [latestBriefState, setLatestBriefState] = useState(null)
  const [downloadedCityId, setDownloadedCityId] = useState(null)
  const downloadTimerRef = useRef(null)

  useEffect(() => {
    return () => {
      if (downloadTimerRef.current) {
        clearTimeout(downloadTimerRef.current)
      }
    }
  }, [])

  const isInsightsTab = activeTab === 'insights'
  const latestBrief =
    latestBriefState?.cityId === cityData?.id ? latestBriefState.brief : null
  const isDownloaded = Boolean(cityData && downloadedCityId === cityData.id)

  const handleExportReport = () => {
    if (!cityData) return
    exportCityReport(cityData, latestBrief)
    setDownloadedCityId(cityData.id)

    if (downloadTimerRef.current) {
      clearTimeout(downloadTimerRef.current)
    }
    downloadTimerRef.current = setTimeout(() => {
      setDownloadedCityId(null)
      downloadTimerRef.current = null
    }, 2000)
  }

  const kpiCards = cityData
    ? [
        {
          label: 'Opportunity Score',
          value: `${cityData.opportunityScore}/100`,
          icon: Target,
          accent: 'text-emerald-300',
          iconWrap: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/25',
        },
        {
          label: 'Market Growth',
          value: cityData.metrics.marketGrowth,
          icon: TrendingUp,
          accent: 'text-teal-300',
          iconWrap: 'bg-teal-500/15 text-teal-400 border-teal-500/25',
        },
        {
          label: 'Foot Traffic',
          value: `${cityData.metrics.footTrafficIndex}/100`,
          icon: Footprints,
          accent: 'text-slate-100',
          iconWrap: 'bg-slate-800 text-emerald-400 border-slate-700',
        },
        {
          label: 'Competition Level',
          value: cityData.metrics.competitionLevel,
          icon: ShieldAlert,
          accent: 'text-slate-100',
          iconWrap: 'bg-slate-800 text-teal-400 border-slate-700',
        },
      ]
    : []

  return (
    <aside
      aria-label="Location intelligence insights"
      className="flex min-h-[420px] flex-col rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4 shadow-xl shadow-black/30 sm:p-5 lg:min-h-[calc(100vh-9.75rem)]"
    >
      {/* Selected city summary + 4-card KPI grid */}
      {cityData && (
        <div className="mb-4 space-y-3">
          <div className="rounded-xl border border-slate-800 bg-slate-950/80 p-3.5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <MapPin
                  className="h-4 w-4 shrink-0 text-emerald-400"
                  aria-hidden="true"
                />
                <h2 className="text-sm font-semibold text-slate-100">
                  {cityData.name}, {cityData.country}
                </h2>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                    cityData.isEstimated
                      ? 'border-amber-500/30 bg-amber-500/10 text-amber-300'
                      : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  }`}
                >
                  {cityData.isEstimated ? 'Estimated Profile' : 'Curated Hub'}
                </span>

                <button
                  type="button"
                  onClick={handleExportReport}
                  className={`inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-semibold transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                    isDownloaded
                      ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-200'
                      : 'border-slate-700 bg-slate-900/90 text-slate-300 hover:border-emerald-500/40 hover:text-emerald-200'
                  }`}
                >
                  {isDownloaded ? (
                    <>
                      <Check className="h-3 w-3 text-emerald-400" aria-hidden="true" />
                      <span>Downloaded</span>
                    </>
                  ) : (
                    <>
                      <Download className="h-3 w-3 text-teal-400" aria-hidden="true" />
                      <span>Export Report</span>
                    </>
                  )}
                </button>
              </div>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              {cityData.summary}
            </p>
          </div>

          <div
            aria-label="City overview KPIs"
            className="grid grid-cols-2 gap-2.5"
          >
            {kpiCards.map(({ label, value, icon: KpiIcon, accent, iconWrap }) => (
              <div
                key={label}
                className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-medium text-slate-400">
                    {label}
                  </span>
                  <span
                    className={`flex h-6 w-6 items-center justify-center rounded-lg border ${iconWrap}`}
                  >
                    <KpiIcon className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                </div>
                <p className={`mt-1.5 text-base font-semibold tracking-tight ${accent}`}>
                  {value}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab navigation */}
      <div
        role="tablist"
        aria-label="Insights view selector"
        className="grid grid-cols-2 gap-1.5 rounded-xl border border-slate-800 bg-slate-950/80 p-1"
      >
        {TABS.map(({ id, label, icon: Icon }) => {
          const isActive = activeTab === id
          return (
            <button
              key={id}
              type="button"
              role="tab"
              id={`tab-${id}`}
              aria-selected={isActive}
              aria-controls={`panel-${id}`}
              onClick={() => onTabChange(id)}
              className={`flex cursor-pointer items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                isActive
                  ? 'bg-gradient-to-r from-emerald-500/20 to-teal-500/15 text-emerald-300 shadow-sm ring-1 ring-emerald-500/30'
                  : 'text-slate-400 hover:bg-slate-900 hover:text-slate-200'
              }`}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </button>
          )
        })}
      </div>

      {/* Tab content */}
      <div
        role="tabpanel"
        id={`panel-${activeTab}`}
        aria-labelledby={`tab-${activeTab}`}
        className="mt-4 flex flex-1 flex-col gap-4"
      >
        {isInsightsTab ? (
          cityData ? (
            <AiInsights
              key={cityData.id}
              cityData={cityData}
              focusedHotspot={focusedHotspot}
              onSelectHotspot={onSelectHotspot}
              onBriefLoaded={(brief) =>
                setLatestBriefState({ cityId: cityData.id, brief })
              }
            />
          ) : (
            <EmptyStateCard
              icon={Sparkles}
              title="Search a city to unlock AI Insights"
              description="Enter any Indian city or click a Quick Hub above to load location KPIs and tailored recommendations from your Business Consultant Agent."
              highlights={[
                {
                  icon: Compass,
                  label: 'Neighborhood Fit',
                  detail: 'Foot traffic, zoning & customer alignment',
                },
                {
                  icon: TrendingUp,
                  label: 'Opportunity Score',
                  detail: 'AI-weighted expansion potential rating',
                },
              ]}
            />
          )
        ) : cityData ? (
          <MarketCharts
            cityData={cityData}
            focusedHotspot={focusedHotspot}
            onSelectHotspot={onSelectHotspot}
          />
        ) : (
          <EmptyStateCard
            icon={LineChart}
            title="Search a city to view Market Charts"
            description="Search any Indian city or pick a Quick Hub above to visualize sector demand shares, category saturation, and growth curves."
            highlights={[
              {
                icon: BarChart3,
                label: 'Category Saturation',
                detail: 'Competitor count vs. neighborhood demand',
              },
              {
                icon: TrendingUp,
                label: 'Demand Velocity',
                detail: 'Projected growth & seasonal traffic curves',
              },
            ]}
          />
        )}
      </div>
    </aside>
  )
}

/**
 * Reusable empty-state card displayed before a city is selected.
 */
function EmptyStateCard({ icon: Icon, title, description, highlights }) {
  return (
    <div className="flex flex-1 flex-col justify-between rounded-xl border border-dashed border-slate-800 bg-slate-950/60 p-5">
      <div className="my-auto py-3 text-center">
        <div className="mx-auto mb-3.5 flex h-11 w-11 items-center justify-center rounded-xl border border-teal-500/30 bg-teal-500/10 text-teal-400">
          <Icon className="h-5 w-5" aria-hidden="true" />
        </div>
        <h3 className="text-base font-semibold text-slate-100">{title}</h3>
        <p className="mt-2 text-xs leading-relaxed text-slate-400 sm:text-sm">
          {description}
        </p>
      </div>

      <div className="mt-4 grid gap-2.5 border-t border-slate-800/80 pt-4">
        {highlights.map(({ icon: ItemIcon, label, detail }) => (
          <div
            key={label}
            className="flex items-start gap-3 rounded-lg border border-slate-800/70 bg-slate-900/60 p-3"
          >
            <div className="mt-0.5 rounded-md bg-emerald-500/10 p-1.5 text-emerald-400">
              <ItemIcon className="h-3.5 w-3.5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs font-medium text-slate-200">{label}</p>
              <p className="text-xs text-slate-400">{detail}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
