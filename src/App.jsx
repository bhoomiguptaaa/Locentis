import { useRef, useState } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import CityCompareModal from './components/CityCompareModal.jsx'
import InsightsPanel from './components/InsightsPanel.jsx'
import MapCanvas from './components/MapCanvas.jsx'
import Navbar from './components/Navbar.jsx'
import {
  analyzeCityData,
  getSuggestedCities,
  isCuratedCity,
} from './services/dataService.js'
import { geocodeCity } from './services/mapService.js'

const SUGGESTED_CITIES = getSuggestedCities()

/**
 * Root Locentis executive dashboard shell connecting India-scoped async city
 * search, geocoding state, city comparison, and hotspot focus synchronization.
 */
export default function App() {
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedCityData, setSelectedCityData] = useState(null)
  const [focusedHotspot, setFocusedHotspot] = useState(null)
  const [activeTab, setActiveTab] = useState('insights')
  const [isSearching, setIsSearching] = useState(false)
  const [searchWarning, setSearchWarning] = useState('')
  const [isCompareOpen, setIsCompareOpen] = useState(false)

  const requestIdRef = useRef(0)
  const abortControllerRef = useRef(null)

  const selectCity = async (cityName) => {
    const trimmed = typeof cityName === 'string' ? cityName.trim() : ''
    if (!trimmed) return

    requestIdRef.current += 1
    const currentRequestId = requestIdRef.current

    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
      abortControllerRef.current = null
    }

    setSearchWarning('')

    if (isCuratedCity(trimmed)) {
      setIsSearching(false)
      const curatedProfile = analyzeCityData(trimmed)
      if (curatedProfile) {
        setFocusedHotspot(null)
        setSearchQuery(curatedProfile.name)
        setSelectedCityData(curatedProfile)
      }
      return
    }

    const controller = new AbortController()
    abortControllerRef.current = controller
    setIsSearching(true)

    try {
      const geocodedData = await geocodeCity(trimmed, {
        signal: controller.signal,
      })
      if (currentRequestId !== requestIdRef.current) return

      if (geocodedData?.notFoundInIndia) {
        setSearchWarning(
          'Locentis currently supports Indian cities only. Try searching an Indian city.',
        )
        return
      }

      const cityProfile = analyzeCityData(trimmed, geocodedData)
      if (cityProfile) {
        setFocusedHotspot(null)
        setSearchQuery(cityProfile.name)
        setSelectedCityData(cityProfile)
      }
    } finally {
      if (currentRequestId === requestIdRef.current) {
        abortControllerRef.current = null
        setIsSearching(false)
      }
    }
  }

  const handleClearCity = () => {
    requestIdRef.current += 1
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
      abortControllerRef.current = null
    }
    setIsSearching(false)
    setSearchWarning('')
    setFocusedHotspot(null)
    setSearchQuery('')
    setSelectedCityData(null)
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
            onSelectHotspot={setFocusedHotspot}
          />
          <InsightsPanel
            activeTab={activeTab}
            onTabChange={setActiveTab}
            cityData={selectedCityData}
            focusedHotspot={focusedHotspot}
            onSelectHotspot={setFocusedHotspot}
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
    </div>
  )
}
