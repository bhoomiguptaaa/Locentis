import { useEffect, useRef, useState } from 'react'
import {
  BarChart3,
  Calculator,
  Check,
  Download,
  FileDown,
  Footprints,
  Gauge,
  LineChart,
  Loader2,
  MapPin,
  ShieldAlert,
  Sparkles,
  Target,
  TrendingUp,
} from 'lucide-react'
import { downloadSitePdfReport } from '../services/spatialApi.js'
import { exportCityReport } from '../utils/exportReport.js'
import AiInsights from './AiInsights.jsx'
import MarketCharts from './MarketCharts.jsx'
import SiteDiscoveryPanel from './SiteDiscoveryPanel.jsx'
import SiteScorePanel from './SiteScorePanel.jsx'
import UnitEconomicsPanel from './UnitEconomicsPanel.jsx'

const TABS = [
  { id: 'site-score', label: 'Site Score', icon: Gauge },
  { id: 'roi-lease', label: 'ROI & Lease', icon: Calculator },
  { id: 'charts', label: 'Market Charts', icon: BarChart3 },
  { id: 'insights', label: 'AI Insights', icon: Sparkles },
]

/**
 * Right-hand executive insights sidebar displaying City Overview KPI cards,
 * executive report export, live Site Score, Market Charts, and AI Insights tabs.
 *
 * @param {object} props
 * @param {'site-score' | 'charts' | 'insights'} props.activeTab
 * @param {(tabId: 'site-score' | 'charts' | 'insights') => void} props.onTabChange
 * @param {object | null} props.cityData
 * @param {object | null} [props.focusedHotspot=null]
 * @param {(hotspot: object | null) => void} [props.onSelectHotspot]
 * @param {object | null} props.siteAnalysis
 * @param {boolean} props.isAnalyzingSite
 * @param {Error | null} props.siteAnalysisError
 * @param {string} props.scanCategory
 * @param {number} props.scanRadius
 * @param {object} props.scoringWeights
 * @param {(weights: object) => void} props.onWeightsChange
 * @param {() => void} props.onResetWeights
 * @param {() => void} props.onRetryScan
 * @param {{ lat: number, lng: number } | null} props.targetCoords
 */
export default function InsightsPanel({
  activeTab,
  onTabChange,
  cityData,
  focusedHotspot = null,
  onSelectHotspot,
  siteAnalysis,
  activeEvidence = null,
  onSelectEvidence,
  isAnalyzingSite,
  siteAnalysisError,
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
  onEconomicsSimulated,
  currentUnitEconomics = null,
  activeProject = null,
  userRentInrSqft = null,
  onApplyUserRent,
  onResetUserRent,
  workspaceMode = 'pin',
  discoveryProps = null,
}) {
  const [latestBriefState, setLatestBriefState] = useState(null)
  const [downloadedCityId, setDownloadedCityId] = useState(null)
  const [isExportingPdf, setIsExportingPdf] = useState(false)
  const [pdfExportError, setPdfExportError] = useState('')
  const downloadTimerRef = useRef(null)

  useEffect(() => {
    return () => {
      if (downloadTimerRef.current) {
        clearTimeout(downloadTimerRef.current)
      }
    }
  }, [])

  const activeSiteKey = siteAnalysis
    ? `${siteAnalysis.location.lat}:${siteAnalysis.location.lng}:${siteAnalysis.radius_m}:${siteAnalysis.business_category}`
    : ''
  const latestBrief =
    cityData && latestBriefState && latestBriefState.cityId === cityData.id
      ? latestBriefState.brief
      : null
  const latestMemoForSite =
    activeSiteKey && latestBriefState && latestBriefState.siteKey === activeSiteKey
      ? latestBriefState.brief
      : null
  const isDownloaded = Boolean(cityData && downloadedCityId === cityData.id)

  const handleExportPdf = async () => {
    if (!siteAnalysis || isExportingPdf) return
    setIsExportingPdf(true)
    setPdfExportError('')
    try {
      await downloadSitePdfReport({
        siteAnalysis,
        economics: currentUnitEconomics,
        memo: latestMemoForSite,
        label: focusedHotspot?.name || cityData?.name || null,
        projectName: activeProject?.name || null,
      })
    } catch (error) {
      setPdfExportError(error?.message || 'Unable to generate PDF brief.')
    } finally {
      setIsExportingPdf(false)
    }
  }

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

  if (workspaceMode === 'discover' && discoveryProps) {
    return (
      <aside
        aria-label="Zero-pin area discovery"
        className="flex min-h-[420px] flex-col rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4 shadow-xl shadow-black/30 sm:p-5 lg:min-h-[calc(100vh-9.75rem)]"
      >
        <SiteDiscoveryPanel {...discoveryProps} />
      </aside>
    )
  }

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
                      <Check
                        className="h-3 w-3 text-emerald-400"
                        aria-hidden="true"
                      />
                      <span>Downloaded</span>
                    </>
                  ) : (
                    <>
                      <Download
                        className="h-3 w-3 text-teal-400"
                        aria-hidden="true"
                      />
                      <span>Export HTML</span>
                    </>
                  )}
                </button>

                {siteAnalysis && (
                  <button
                    type="button"
                    disabled={isExportingPdf}
                    onClick={handleExportPdf}
                    className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full border border-emerald-500/45 bg-emerald-500/15 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-200 transition hover:bg-emerald-500/25 disabled:cursor-wait disabled:opacity-60"
                  >
                    {isExportingPdf ? (
                      <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                    ) : (
                      <FileDown className="h-3 w-3 text-emerald-400" aria-hidden="true" />
                    )}
                    <span>{isExportingPdf ? 'Generating...' : 'Export PDF'}</span>
                  </button>
                )}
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
                <p
                  className={`mt-1.5 text-base font-semibold tracking-tight ${accent}`}
                >
                  {value}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Direct map-pin PDF export bar when no city overview card is shown */}
      {!cityData && siteAnalysis && (
        <div className="mb-3 flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/80 px-3 py-2">
          <span className="text-xs font-medium text-slate-300">
            Scanned Pin ({siteAnalysis.location.lat.toFixed(4)}°, {siteAnalysis.location.lng.toFixed(4)}°)
          </span>
          <button
            type="button"
            disabled={isExportingPdf}
            onClick={handleExportPdf}
            className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full border border-emerald-500/45 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 transition hover:bg-emerald-500/25 disabled:cursor-wait disabled:opacity-60"
          >
            {isExportingPdf ? (
              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
            ) : (
              <FileDown className="h-3 w-3 text-emerald-400" aria-hidden="true" />
            )}
            <span>{isExportingPdf ? 'Generating...' : 'Export PDF'}</span>
          </button>
        </div>
      )}

      {pdfExportError && (
        <div
          role="alert"
          className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-200"
        >
          {pdfExportError}
        </div>
      )}

      {/* 4-Tab navigation */}
      <div
        role="tablist"
        aria-label="Insights view selector"
        className="grid grid-cols-2 gap-1 rounded-xl border border-slate-800 bg-slate-950/80 p-1 2xl:grid-cols-4"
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
              className={`flex cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2 py-2 text-xs font-medium transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                isActive
                  ? 'bg-gradient-to-r from-emerald-500/20 to-teal-500/15 text-emerald-300 shadow-sm ring-1 ring-emerald-500/30'
                  : 'text-slate-400 hover:bg-slate-900 hover:text-slate-200'
              }`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate">{label}</span>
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
        {activeTab === 'site-score' && (
          <SiteScorePanel
            siteAnalysis={siteAnalysis}
            isAnalyzing={isAnalyzingSite}
            analysisError={siteAnalysisError}
            scanCategory={scanCategory}
            scanRadius={scanRadius}
            scoringWeights={scoringWeights}
            onWeightsChange={onWeightsChange}
            onResetWeights={onResetWeights}
            onRetryScan={onRetryScan}
            targetCoords={targetCoords}
            onSaveToShortlist={onSaveToShortlist}
            isSavingShortlist={isSavingShortlist}
            isSiteShortlisted={isSiteShortlisted}
            shortlistError={shortlistError}
            userRentInrSqft={userRentInrSqft}
            onApplyUserRent={onApplyUserRent}
            onResetUserRent={onResetUserRent}
          />
        )}

        {activeTab === 'roi-lease' && (
          <UnitEconomicsPanel
            key={
              siteAnalysis
                ? `${siteAnalysis.location.lat}:${siteAnalysis.location.lng}:${siteAnalysis.business_category}:${siteAnalysis.radius_m}:${siteAnalysis.scoring?.estimated_rent_inr_sqft?.effective_rent_inr_sqft ?? ''}`
                : 'no-econ-site'
            }
            siteAnalysis={siteAnalysis}
            isAnalyzingSite={isAnalyzingSite}
            onSimulationUpdated={onEconomicsSimulated}
            onApplyUserRent={onApplyUserRent}
          />
        )}

        {activeTab === 'charts' &&
          (cityData ? (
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
          ))}

        {activeTab === 'insights' && (
          <AiInsights
            key={
              siteAnalysis
                ? `${siteAnalysis.location.lat}:${siteAnalysis.location.lng}:${siteAnalysis.radius_m}:${siteAnalysis.business_category}:${siteAnalysis.catchment?.mode || 'walk_in'}:${siteAnalysis.catchment?.travel_time_min || 0}`
                : 'no-site-scan'
            }
            siteAnalysis={siteAnalysis}
            isAnalyzingSite={isAnalyzingSite}
            activeEvidence={activeEvidence}
            onSelectEvidence={onSelectEvidence}
            onBriefLoaded={(brief) =>
              setLatestBriefState({
                cityId: cityData?.id || 'pin-scan',
                siteKey: activeSiteKey,
                brief,
              })
            }
          />
        )}
      </div>
    </aside>
  )
}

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
