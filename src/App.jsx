import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import CityCompareModal from './components/CityCompareModal.jsx'
import InsightsPanel from './components/InsightsPanel.jsx'
import MapCanvas from './components/MapCanvas.jsx'
import Navbar from './components/Navbar.jsx'
import ShortlistModal from './components/ShortlistModal.jsx'
import {
  analyzeCityData,
  getSuggestedCities,
  isCuratedCity,
} from './services/dataService.js'
import { geocodeCity } from './services/mapService.js'
import {
  analyzeSite,
  deleteShortlistSite,
  fetchShortlist,
  rescoreSite,
  saveSiteToShortlist,
} from './services/spatialApi.js'

const SUGGESTED_CITIES = getSuggestedCities()

const DEFAULT_SCORING_WEIGHTS = {
  demand: 0.35,
  competition: 0.3,
  synergy: 0.2,
  accessibility: 0.15,
}

function buildSiteKey(siteAnalysis) {
  if (!siteAnalysis) return ''
  return `${siteAnalysis.location.lat}:${siteAnalysis.location.lng}:${siteAnalysis.radius_m}:${siteAnalysis.business_category}`
}

/**
 * Root Locentis executive dashboard shell connecting India-scoped city search,
 * live FastAPI + OSM spatial site analysis, shortlist persistence, and comparison.
 */
export default function App() {
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedCityData, setSelectedCityData] = useState(null)
  const [focusedHotspot, setFocusedHotspot] = useState(null)
  const [activeTab, setActiveTab] = useState('site-score')
  const [isSearching, setIsSearching] = useState(false)
  const [searchWarning, setSearchWarning] = useState('')
  const [isCompareOpen, setIsCompareOpen] = useState(false)

  // Live FastAPI spatial scan & scoring state
  const [scanCategory, setScanCategory] = useState('cafe_fnb')
  const [scanRadius, setScanRadius] = useState(1000)
  const [scoringWeights, setScoringWeights] = useState(DEFAULT_SCORING_WEIGHTS)
  const [targetCoords, setTargetCoords] = useState(null)
  const [siteAnalysis, setSiteAnalysis] = useState(null)
  const [isAnalyzingSite, setIsAnalyzingSite] = useState(false)
  const [siteAnalysisError, setSiteAnalysisError] = useState(null)

  // SQLite shortlist & site comparison modal state
  const [shortlistItems, setShortlistItems] = useState([])
  const [isShortlistOpen, setIsShortlistOpen] = useState(false)
  const [isSavingShortlist, setIsSavingShortlist] = useState(false)
  const [savedSiteKey, setSavedSiteKey] = useState('')
  const [shortlistError, setShortlistError] = useState(null)
  const [latestEconomicsState, setLatestEconomicsState] = useState(null)

  const geocodeRequestIdRef = useRef(0)
  const geocodeAbortRef = useRef(null)

  const scanRequestIdRef = useRef(0)
  const scanAbortRef = useRef(null)

  const rescoreTimerRef = useRef(null)
  const rescoreAbortRef = useRef(null)

  const currentSiteKey = buildSiteKey(siteAnalysis)
  const isSiteShortlisted = Boolean(
    currentSiteKey && savedSiteKey === currentSiteKey,
  )
  const currentUnitEconomics =
    latestEconomicsState && latestEconomicsState.siteKey === currentSiteKey
      ? latestEconomicsState.data
      : null

  const cancelPendingRescore = () => {
    if (rescoreTimerRef.current) {
      clearTimeout(rescoreTimerRef.current)
      rescoreTimerRef.current = null
    }
    if (rescoreAbortRef.current) {
      rescoreAbortRef.current.abort()
      rescoreAbortRef.current = null
    }
  }

  const cancelPendingScan = () => {
    scanRequestIdRef.current += 1
    if (scanAbortRef.current) {
      scanAbortRef.current.abort()
      scanAbortRef.current = null
    }
    cancelPendingRescore()
  }

  useEffect(() => {
    const shortlistController = new AbortController()
    fetchShortlist({ signal: shortlistController.signal })
      .then((items) => {
        if (!shortlistController.signal.aborted && Array.isArray(items)) {
          setShortlistItems(items)
        }
      })
      .catch(() => {})

    return () => {
      shortlistController.abort()
      if (geocodeAbortRef.current) geocodeAbortRef.current.abort()
      if (scanAbortRef.current) scanAbortRef.current.abort()
      if (rescoreAbortRef.current) rescoreAbortRef.current.abort()
      if (rescoreTimerRef.current) clearTimeout(rescoreTimerRef.current)
    }
  }, [])

  const runSpatialScan = async ({
    lat,
    lng,
    radius = scanRadius,
    category = scanCategory,
    cityName = selectedCityData?.name || null,
    weights = scoringWeights,
  }) => {
    cancelPendingScan()
    const requestId = scanRequestIdRef.current

    const controller = new AbortController()
    scanAbortRef.current = controller
    setIsAnalyzingSite(true)
    setSiteAnalysisError(null)
    setShortlistError(null)

    try {
      const result = await analyzeSite(
        {
          lat,
          lng,
          radius_m: radius,
          business_category: category,
          city_name: cityName,
          weights,
        },
        { signal: controller.signal },
      )

      if (controller.signal.aborted || requestId !== scanRequestIdRef.current) {
        return
      }
      setSiteAnalysis(result)
      setSiteAnalysisError(null)
    } catch (error) {
      if (
        error?.name === 'AbortError' ||
        controller.signal.aborted ||
        requestId !== scanRequestIdRef.current
      ) {
        return
      }
      setSiteAnalysisError(error)
    } finally {
      if (requestId === scanRequestIdRef.current) {
        scanAbortRef.current = null
        setIsAnalyzingSite(false)
      }
    }
  }

  const selectCity = async (cityName) => {
    const trimmed = typeof cityName === 'string' ? cityName.trim() : ''
    if (!trimmed) return

    geocodeRequestIdRef.current += 1
    const currentRequestId = geocodeRequestIdRef.current

    if (geocodeAbortRef.current) {
      geocodeAbortRef.current.abort()
      geocodeAbortRef.current = null
    }

    setSearchWarning('')

    if (isCuratedCity(trimmed)) {
      setIsSearching(false)
      const curatedProfile = analyzeCityData(trimmed)
      if (curatedProfile) {
        const nextCoords = {
          lat: curatedProfile.coordinates[1],
          lng: curatedProfile.coordinates[0],
        }
        setFocusedHotspot(null)
        setSearchQuery(curatedProfile.name)
        setSelectedCityData(curatedProfile)
        setTargetCoords(nextCoords)
        runSpatialScan({
          ...nextCoords,
          cityName: curatedProfile.name,
        })
      }
      return
    }

    const controller = new AbortController()
    geocodeAbortRef.current = controller
    setIsSearching(true)

    try {
      const geocodedData = await geocodeCity(trimmed, {
        signal: controller.signal,
      })
      if (currentRequestId !== geocodeRequestIdRef.current) return

      if (geocodedData?.notFoundInIndia) {
        setSearchWarning(
          'Locentis currently supports Indian cities only. Try searching an Indian city.',
        )
        return
      }

      const cityProfile = analyzeCityData(trimmed, geocodedData)
      if (cityProfile) {
        const nextCoords = {
          lat: cityProfile.coordinates[1],
          lng: cityProfile.coordinates[0],
        }
        setFocusedHotspot(null)
        setSearchQuery(cityProfile.name)
        setSelectedCityData(cityProfile)
        setTargetCoords(nextCoords)
        runSpatialScan({
          ...nextCoords,
          cityName: cityProfile.name,
        })
      }
    } finally {
      if (currentRequestId === geocodeRequestIdRef.current) {
        geocodeAbortRef.current = null
        setIsSearching(false)
      }
    }
  }

  const handleSelectHotspot = (hotspot) => {
    setFocusedHotspot(hotspot)
    if (!hotspot) return

    const nextCoords = {
      lat: hotspot.coordinates[1],
      lng: hotspot.coordinates[0],
    }
    setTargetCoords(nextCoords)
    runSpatialScan({
      ...nextCoords,
      cityName: selectedCityData?.name || null,
    })
  }

  const handleScanLocation = ({ lat, lng }) => {
    setFocusedHotspot(null)
    setSearchWarning('')
    const nextCoords = { lat, lng }
    setTargetCoords(nextCoords)
    runSpatialScan({
      lat,
      lng,
      cityName: selectedCityData?.name || null,
    })
  }

  const handleCategoryChange = (nextCategory) => {
    setScanCategory(nextCategory)
    if (targetCoords) {
      runSpatialScan({
        ...targetCoords,
        category: nextCategory,
      })
    }
  }

  const handleRadiusChange = (nextRadius) => {
    setScanRadius(nextRadius)
    if (targetCoords) {
      runSpatialScan({
        ...targetCoords,
        radius: nextRadius,
      })
    }
  }

  const handleWeightsChange = (nextWeights) => {
    setScoringWeights(nextWeights)
    if (!targetCoords || !siteAnalysis?.pois) return

    cancelPendingRescore()
    rescoreTimerRef.current = setTimeout(async () => {
      const controller = new AbortController()
      rescoreAbortRef.current = controller

      try {
        const rescored = await rescoreSite(
          {
            lat: targetCoords.lat,
            lng: targetCoords.lng,
            radius_m: scanRadius,
            business_category: scanCategory,
            city_name: selectedCityData?.name || null,
            weights: nextWeights,
            pois: siteAnalysis.pois,
          },
          { signal: controller.signal },
        )

        if (!controller.signal.aborted) {
          setSiteAnalysis(rescored)
          setSiteAnalysisError(null)
        }
      } catch (error) {
        if (error?.name !== 'AbortError' && !controller.signal.aborted) {
          setSiteAnalysisError(error)
        }
      } finally {
        if (rescoreAbortRef.current === controller) {
          rescoreAbortRef.current = null
        }
      }
    }, 200)
  }

  const handleResetWeights = () => {
    handleWeightsChange(DEFAULT_SCORING_WEIGHTS)
  }

  const handleRetryScan = () => {
    if (!targetCoords) return
    runSpatialScan({ ...targetCoords })
  }

  const handleSaveToShortlist = async ({ label }) => {
    if (!siteAnalysis) return false
    setIsSavingShortlist(true)
    setShortlistError(null)

    try {
      const saved = await saveSiteToShortlist({
        label,
        site_analysis: siteAnalysis,
        unit_economics: currentUnitEconomics,
      })
      setShortlistItems((prev) => [saved, ...prev.filter((i) => i.id !== saved.id)])
      setSavedSiteKey(buildSiteKey(siteAnalysis))
      return true
    } catch (error) {
      setShortlistError(error)
      return false
    } finally {
      setIsSavingShortlist(false)
    }
  }

  const handleDeleteShortlistSite = async (siteId) => {
    await deleteShortlistSite(siteId)
    setShortlistItems((prev) => prev.filter((item) => item.id !== siteId))
  }

  const handleLoadShortlistedSite = (site) => {
    const cityName = site.city_name || 'India Site'
    const cityProfile = analyzeCityData(cityName, {
      name: cityName,
      country: 'India',
      coordinates: [site.lng, site.lat],
    })

    const nextCoords = { lat: site.lat, lng: site.lng }
    setFocusedHotspot(null)
    setSearchWarning('')
    setSearchQuery(cityProfile?.name || cityName)
    setSelectedCityData(cityProfile)
    setScanCategory(site.business_category)
    setScanRadius(site.radius_m)
    setTargetCoords(nextCoords)
    setActiveTab('site-score')

    if (site.site_analysis) {
      setSiteAnalysis(site.site_analysis)
      setSiteAnalysisError(null)
      setSavedSiteKey(buildSiteKey(site.site_analysis))
    } else {
      runSpatialScan({
        ...nextCoords,
        radius: site.radius_m,
        category: site.business_category,
        cityName: cityProfile?.name || cityName,
      })
    }
  }

  const handleClearCity = () => {
    geocodeRequestIdRef.current += 1
    if (geocodeAbortRef.current) {
      geocodeAbortRef.current.abort()
      geocodeAbortRef.current = null
    }
    cancelPendingScan()
    setIsSearching(false)
    setIsAnalyzingSite(false)
    setSearchWarning('')
    setShortlistError(null)
    setFocusedHotspot(null)
    setSearchQuery('')
    setSelectedCityData(null)
    setTargetCoords(null)
    setSiteAnalysis(null)
    setSiteAnalysisError(null)
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <Navbar
        searchQuery={searchQuery}
        onSearchQueryChange={setSearchQuery}
        onSearchSubmit={selectCity}
        suggestedCities={SUGGESTED_CITIES}
        selectedCityData={selectedCityData}
        onSelectSuggestedCity={selectCity}
        onClearCity={handleClearCity}
        onOpenCompare={() => setIsCompareOpen(true)}
        onOpenShortlist={() => setIsShortlistOpen(true)}
        shortlistCount={shortlistItems.length}
        isSearching={isSearching}
      />

      <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-5 sm:px-6">
        {searchWarning && (
          <div
            role="alert"
            className="mb-4 flex items-center justify-between gap-3 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200 shadow-sm"
          >
            <div className="flex items-center gap-2.5">
              <AlertTriangle
                className="h-4 w-4 shrink-0 text-amber-300"
                aria-hidden="true"
              />
              <span>{searchWarning}</span>
            </div>
            <button
              type="button"
              onClick={() => setSearchWarning('')}
              aria-label="Dismiss warning"
              className="cursor-pointer rounded-md p-1 text-amber-300 transition hover:bg-amber-500/20 hover:text-amber-100"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,65fr)_minmax(0,35fr)] lg:items-start">
          <MapCanvas
            cityData={selectedCityData}
            isSearching={isSearching}
            focusedHotspot={focusedHotspot}
            onSelectHotspot={handleSelectHotspot}
            scanCategory={scanCategory}
            onScanCategoryChange={handleCategoryChange}
            scanRadius={scanRadius}
            onScanRadiusChange={handleRadiusChange}
            targetCoords={targetCoords}
            onScanLocation={handleScanLocation}
            siteAnalysis={siteAnalysis}
            isAnalyzingSite={isAnalyzingSite}
            siteAnalysisError={siteAnalysisError}
          />
          <InsightsPanel
            activeTab={activeTab}
            onTabChange={setActiveTab}
            cityData={selectedCityData}
            focusedHotspot={focusedHotspot}
            onSelectHotspot={handleSelectHotspot}
            siteAnalysis={siteAnalysis}
            isAnalyzingSite={isAnalyzingSite}
            siteAnalysisError={siteAnalysisError}
            scanCategory={scanCategory}
            scanRadius={scanRadius}
            scoringWeights={scoringWeights}
            onWeightsChange={handleWeightsChange}
            onResetWeights={handleResetWeights}
            onRetryScan={handleRetryScan}
            targetCoords={targetCoords}
            onSaveToShortlist={handleSaveToShortlist}
            isSavingShortlist={isSavingShortlist}
            isSiteShortlisted={isSiteShortlisted}
            shortlistError={shortlistError}
            onEconomicsSimulated={(data) =>
              setLatestEconomicsState({ siteKey: currentSiteKey, data })
            }
          />
        </div>
      </main>

      {isCompareOpen && (
        <CityCompareModal
          isOpen={isCompareOpen}
          onClose={() => setIsCompareOpen(false)}
          initialCityName={selectedCityData?.name}
          onSelectCity={selectCity}
        />
      )}

      {isShortlistOpen && (
        <ShortlistModal
          isOpen={isShortlistOpen}
          onClose={() => setIsShortlistOpen(false)}
          shortlistItems={shortlistItems}
          onDeleteSite={handleDeleteShortlistSite}
          onLoadSite={handleLoadShortlistedSite}
        />
      )}
    </div>
  )
}
