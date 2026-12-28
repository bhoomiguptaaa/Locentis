import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import CityCompareModal from './components/CityCompareModal.jsx'
import InsightsPanel from './components/InsightsPanel.jsx'
import MapCanvas from './components/MapCanvas.jsx'
import Navbar from './components/Navbar.jsx'
import ShortlistModal from './components/ShortlistModal.jsx'
import ValidationModal from './components/ValidationModal.jsx'
import {
  analyzeCityData,
  getSuggestedCities,
  isCuratedCity,
} from './services/dataService.js'
import { geocodeCity } from './services/mapService.js'
import {
  analyzeSite,
  deleteShortlistSite,
  fetchCategoryProfiles,
  fetchShortlist,
  rescoreSite,
  saveSiteToShortlist,
} from './services/spatialApi.js'
import { FALLBACK_SCORING_WEIGHTS } from './constants/categories.js'

const SUGGESTED_CITIES = getSuggestedCities()

const DEFAULT_SERVICE_MODE_BY_CATEGORY = {
  cafe_fnb: 'walk_in',
  retail: 'walk_in',
  tech_coworking: 'walk_in',
  health_wellness: 'walk_in',
  cloud_kitchen: 'delivery',
  quick_commerce: 'delivery',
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
  const [serviceMode, setServiceMode] = useState('walk_in')
  const [scanRadius, setScanRadius] = useState(1000)
  const [travelTimeMin, setTravelTimeMin] = useState(15)
  const [categoryProfiles, setCategoryProfiles] = useState(null)
  const [scoringWeights, setScoringWeights] = useState(null)
  const [targetCoords, setTargetCoords] = useState(null)
  const [userRentInrSqft, setUserRentInrSqft] = useState(null)
  const [siteAnalysis, setSiteAnalysis] = useState(null)
  const [activeEvidence, setActiveEvidence] = useState(null)
  const [isAnalyzingSite, setIsAnalyzingSite] = useState(false)
  const [siteAnalysisError, setSiteAnalysisError] = useState(null)

  // SQLite shortlist & site comparison modal state
  const [shortlistItems, setShortlistItems] = useState([])
  const [isShortlistOpen, setIsShortlistOpen] = useState(false)
  const [isValidationOpen, setIsValidationOpen] = useState(false)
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
    const profilesController = new AbortController()

    fetchShortlist({ signal: shortlistController.signal })
      .then((items) => {
        if (!shortlistController.signal.aborted && Array.isArray(items)) {
          setShortlistItems(items)
        }
      })
      .catch(() => {})

    fetchCategoryProfiles({ signal: profilesController.signal })
      .then((profiles) => {
        if (!profilesController.signal.aborted && profiles) {
          setCategoryProfiles(profiles)
        }
      })
      .catch(() => {})

    return () => {
      shortlistController.abort()
      profilesController.abort()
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
    mode = serviceMode,
    travelMinutes = travelTimeMin,
    cityName = selectedCityData?.name || null,
    weights = scoringWeights,
    userRent = userRentInrSqft,
  }) => {
    cancelPendingScan()
    const requestId = scanRequestIdRef.current

    const isSameCatchment =
      siteAnalysis &&
      Math.abs(siteAnalysis.location.lat - lat) < 1e-6 &&
      Math.abs(siteAnalysis.location.lng - lng) < 1e-6 &&
      siteAnalysis.business_category === category &&
      (siteAnalysis.catchment?.mode || 'walk_in') === mode &&
      siteAnalysis.radius_m === radius &&
      (mode !== 'delivery' ||
        siteAnalysis.catchment?.travel_time_min === travelMinutes)

    if (!isSameCatchment) {
      setSiteAnalysis(null)
    }

    const controller = new AbortController()
    scanAbortRef.current = controller
    setIsAnalyzingSite(true)
    setSiteAnalysisError(null)
    setShortlistError(null)
    setActiveEvidence(null)

    try {
      const result = await analyzeSite(
        {
          lat,
          lng,
          radius_m: radius,
          business_category: category,
          city_name: cityName,
          weights,
          service_mode: mode,
          travel_time_min: travelMinutes,
          user_rent_inr_sqft: userRent,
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
        setUserRentInrSqft(null)
        runSpatialScan({
          ...nextCoords,
          cityName: curatedProfile.name,
          userRent: null,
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
        setUserRentInrSqft(null)
        runSpatialScan({
          ...nextCoords,
          cityName: cityProfile.name,
          userRent: null,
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
    setUserRentInrSqft(null)
    runSpatialScan({
      ...nextCoords,
      cityName: selectedCityData?.name || null,
      userRent: null,
    })
  }

  const handleScanLocation = ({ lat, lng }) => {
    setFocusedHotspot(null)
    setSearchWarning('')
    const nextCoords = { lat, lng }
    setTargetCoords(nextCoords)
    setUserRentInrSqft(null)
    runSpatialScan({
      lat,
      lng,
      cityName: selectedCityData?.name || null,
      userRent: null,
    })
  }

  const handleCategoryChange = (nextCategory) => {
    const nextMode =
      categoryProfiles?.[nextCategory]?.default_mode ||
      DEFAULT_SERVICE_MODE_BY_CATEGORY[nextCategory] ||
      'walk_in'

    setScanCategory(nextCategory)
    setServiceMode(nextMode)
    setScoringWeights(null)
    setUserRentInrSqft(null)
    cancelPendingRescore()
    if (targetCoords) {
      runSpatialScan({
        ...targetCoords,
        category: nextCategory,
        mode: nextMode,
        weights: null,
        userRent: null,
      })
    }
  }

  const handleServiceModeChange = (nextMode) => {
    setServiceMode(nextMode)
    if (targetCoords) {
      runSpatialScan({
        ...targetCoords,
        mode: nextMode,
      })
    }
  }

  const handleRadiusChange = (nextRadius) => {
    setScanRadius(nextRadius)
    if (targetCoords) {
      runSpatialScan({
        ...targetCoords,
        mode: 'walk_in',
        radius: nextRadius,
      })
    }
  }

  const handleTravelTimeChange = (nextMinutes) => {
    setTravelTimeMin(nextMinutes)
    if (targetCoords) {
      runSpatialScan({
        ...targetCoords,
        mode: 'delivery',
        travelMinutes: nextMinutes,
      })
    }
  }

  const triggerDebouncedRescore = (weightsToApply) => {
    if (
      !targetCoords ||
      !siteAnalysis?.pois ||
      siteAnalysis.business_category !== scanCategory ||
      (siteAnalysis.catchment?.mode || 'walk_in') !== serviceMode
    ) {
      return
    }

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
            weights: weightsToApply,
            pois: siteAnalysis.pois,
            service_mode: serviceMode,
            travel_time_min: travelTimeMin,
            user_rent_inr_sqft: userRentInrSqft,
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

  const applyUserRentNow = async (nextRent) => {
    setUserRentInrSqft(nextRent)
    setActiveEvidence(null)
    if (
      !targetCoords ||
      !siteAnalysis?.pois ||
      siteAnalysis.business_category !== scanCategory ||
      (siteAnalysis.catchment?.mode || 'walk_in') !== serviceMode
    ) {
      return
    }

    cancelPendingRescore()
    const controller = new AbortController()
    rescoreAbortRef.current = controller
    const weightsForRescore =
      scoringWeights ||
      (siteAnalysis?.business_category === scanCategory &&
        siteAnalysis?.scoring?.category_profile?.default_weights) ||
      categoryProfiles?.[scanCategory]?.default_weights ||
      FALLBACK_SCORING_WEIGHTS

    try {
      const rescored = await rescoreSite(
        {
          lat: targetCoords.lat,
          lng: targetCoords.lng,
          radius_m: scanRadius,
          business_category: scanCategory,
          city_name: selectedCityData?.name || null,
          weights: weightsForRescore,
          pois: siteAnalysis.pois,
          service_mode: serviceMode,
          travel_time_min: travelTimeMin,
          user_rent_inr_sqft: nextRent,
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
  }

  const handleWeightsChange = (nextWeights) => {
    setScoringWeights(nextWeights)
    triggerDebouncedRescore(nextWeights)
  }

  const handleResetWeights = () => {
    setScoringWeights(null)
    const categoryDefaults =
      (siteAnalysis?.business_category === scanCategory &&
        siteAnalysis?.scoring?.category_profile?.default_weights) ||
      categoryProfiles?.[scanCategory]?.default_weights ||
      FALLBACK_SCORING_WEIGHTS
    triggerDebouncedRescore(categoryDefaults)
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
    const savedMode =
      site.site_analysis?.catchment?.mode ||
      DEFAULT_SERVICE_MODE_BY_CATEGORY[site.business_category] ||
      'walk_in'
    const savedTravelMin =
      site.site_analysis?.catchment?.travel_time_min || 15

    setScanCategory(site.business_category)
    setServiceMode(savedMode)
    setScanRadius(site.radius_m)
    setTravelTimeMin(savedTravelMin)
    setScoringWeights(null)
    setTargetCoords(nextCoords)
    setUserRentInrSqft(
      site.site_analysis?.scoring?.estimated_rent_inr_sqft?.user_quoted_inr_sqft ?? null,
    )
    setActiveTab('site-score')
    setActiveEvidence(null)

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
    setUserRentInrSqft(null)
    setSiteAnalysis(null)
    setActiveEvidence(null)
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
        onOpenValidation={() => setIsValidationOpen(true)}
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
            serviceMode={serviceMode}
            onServiceModeChange={handleServiceModeChange}
            scanRadius={scanRadius}
            onScanRadiusChange={handleRadiusChange}
            travelTimeMin={travelTimeMin}
            onTravelTimeChange={handleTravelTimeChange}
            targetCoords={targetCoords}
            onScanLocation={handleScanLocation}
            siteAnalysis={siteAnalysis}
            activeEvidence={activeEvidence}
            onClearEvidence={() => setActiveEvidence(null)}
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
            activeEvidence={activeEvidence}
            onSelectEvidence={setActiveEvidence}
            isAnalyzingSite={isAnalyzingSite}
            siteAnalysisError={siteAnalysisError}
            scanCategory={scanCategory}
            scanRadius={scanRadius}
            scoringWeights={
              scoringWeights ||
              (siteAnalysis?.business_category === scanCategory &&
                siteAnalysis?.scoring?.category_profile?.default_weights) ||
              categoryProfiles?.[scanCategory]?.default_weights ||
              FALLBACK_SCORING_WEIGHTS
            }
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
            userRentInrSqft={userRentInrSqft}
            onApplyUserRent={applyUserRentNow}
            onResetUserRent={() => applyUserRentNow(null)}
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

      {isValidationOpen && (
        <ValidationModal
          isOpen={isValidationOpen}
          onClose={() => setIsValidationOpen(false)}
        />
      )}
    </div>
  )
}
