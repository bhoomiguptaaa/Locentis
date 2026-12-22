import { useEffect, useRef } from 'react'
import mapboxgl from 'mapbox-gl'
import 'mapbox-gl/dist/mapbox-gl.css'
import {
  Globe2,
  KeyRound,
  Layers,
  Loader2,
  Map,
  MapPin,
  Navigation,
} from 'lucide-react'
import { getMapboxToken, hasMapboxToken } from '../services/mapService.js'

const DEFAULT_CENTER = [78.9629, 22.5937]
const DEFAULT_ZOOM = 4.2
const INDIA_MAX_BOUNDS = [
  [66.0, 5.5],
  [99.0, 38.5],
]

/**
 * Creates a styled emerald/teal Mapbox marker element.
 * Visual scale animations live on an inner span so they never interfere with
 * Mapbox GL JS positioning transforms on the outer marker wrapper.
 */
function createMarkerElement(hotspot) {
  const button = document.createElement('button')
  button.type = 'button'
  button.setAttribute('aria-label', `${hotspot.name} hotspot marker`)
  button.style.cssText =
    'width:28px;height:28px;display:flex;align-items:center;justify-content:center;background:transparent;border:none;padding:0;cursor:pointer;'

  const halo = document.createElement('span')
  halo.dataset.role = 'halo'
  halo.style.cssText =
    'width:26px;height:26px;border-radius:9999px;background:rgba(16,185,129,0.22);border:1px solid rgba(45,212,191,0.55);display:flex;align-items:center;justify-content:center;transition:transform 160ms ease,background-color 160ms ease,box-shadow 160ms ease;box-shadow:0 0 14px rgba(16,185,129,0.45);'

  const core = document.createElement('span')
  core.style.cssText =
    'width:12px;height:12px;border-radius:9999px;background:linear-gradient(135deg,#34d399,#14b8a6);border:2px solid #020617;'

  halo.appendChild(core)
  button.appendChild(halo)

  button.addEventListener('mouseenter', () => {
    halo.style.transform = 'scale(1.16)'
  })
  button.addEventListener('mouseleave', () => {
    if (button.dataset.active !== 'true') {
      halo.style.transform = 'scale(1)'
    }
  })

  return button
}

/**
 * Updates visual highlight state for an active marker element.
 */
function setMarkerActiveState(button, isActive) {
  button.dataset.active = isActive ? 'true' : 'false'
  const halo = button.querySelector('[data-role="halo"]')
  if (!halo) return

  if (isActive) {
    halo.style.transform = 'scale(1.22)'
    halo.style.background = 'rgba(20, 184, 166, 0.36)'
    halo.style.boxShadow = '0 0 20px rgba(45, 212, 191, 0.72)'
  } else {
    halo.style.transform = 'scale(1)'
    halo.style.background = 'rgba(16, 185, 129, 0.22)'
    halo.style.boxShadow = '0 0 14px rgba(16, 185, 129, 0.45)'
  }
}

/**
 * Builds a dark-themed DOM node for Mapbox popups without raw HTML string interpolation.
 */
function createPopupContent(hotspot) {
  const root = document.createElement('div')
  root.style.cssText = 'min-width:210px;max-width:250px;font-family:inherit;'

  const topRow = document.createElement('div')
  topRow.style.cssText =
    'display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;padding-right:16px;'

  const badge = document.createElement('span')
  badge.textContent = hotspot.category
  badge.style.cssText =
    'display:inline-block;font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:#5eead4;background:rgba(20,184,166,0.14);border:1px solid rgba(45,212,191,0.3);border-radius:9999px;padding:2px 8px;'

  const score = document.createElement('span')
  score.textContent = `${hotspot.opportunityScore}/100`
  score.style.cssText =
    'font-size:11px;font-weight:700;color:#6ee7b7;white-space:nowrap;'

  topRow.appendChild(badge)
  topRow.appendChild(score)

  const title = document.createElement('h4')
  title.textContent = hotspot.name
  title.style.cssText =
    'margin:0 0 4px 0;font-size:13px;font-weight:600;line-height:1.3;color:#f8fafc;'

  const desc = document.createElement('p')
  desc.textContent = hotspot.highlight
  desc.style.cssText =
    'margin:0;font-size:11.5px;line-height:1.45;color:#94a3b8;'

  root.appendChild(topRow)
  root.appendChild(title)
  root.appendChild(desc)

  return root
}

/**
 * Interactive Mapbox GL JS workspace displaying city centers, floating coordinate
 * badges, commercial hotspot markers/popups, and synchronized hotspot navigation.
 *
 * @param {object} props
 * @param {object | null} props.cityData - Resolved city intelligence profile.
 * @param {boolean} [props.isSearching=false] - True while forward geocoding is running.
 * @param {object | null} [props.focusedHotspot=null] - Currently focused hotspot synced with charts.
 * @param {(hotspot: object | null) => void} [props.onSelectHotspot] - Updates shared focused hotspot.
 */
export default function MapCanvas({
  cityData,
  isSearching = false,
  focusedHotspot = null,
  onSelectHotspot,
}) {
  const mapboxReady = hasMapboxToken()

  if (!mapboxReady) {
    return (
      <MapPlaceholderFallback
        cityData={cityData}
        isSearching={isSearching}
        focusedHotspot={focusedHotspot}
        onSelectHotspot={onSelectHotspot}
      />
    )
  }

  return (
    <LiveMapboxCanvas
      cityData={cityData}
      isSearching={isSearching}
      focusedHotspot={focusedHotspot}
      onSelectHotspot={onSelectHotspot}
    />
  )
}

function LiveMapboxCanvas({
  cityData,
  isSearching,
  focusedHotspot,
  onSelectHotspot,
}) {
  const mapContainerRef = useRef(null)
  const mapRef = useRef(null)
  const hotspotEntriesRef = useRef([])
  const focusedHotspotRef = useRef(focusedHotspot)
  const onSelectHotspotRef = useRef(onSelectHotspot)
  const isSwitchingPopupRef = useRef(false)

  useEffect(() => {
    focusedHotspotRef.current = focusedHotspot
    onSelectHotspotRef.current = onSelectHotspot
  }, [focusedHotspot, onSelectHotspot])

  // Initialize Mapbox GL JS instance once and clean up on unmount.
  useEffect(() => {
    const container = mapContainerRef.current
    if (!container) return undefined

    mapboxgl.accessToken = getMapboxToken()

    const map = new mapboxgl.Map({
      container,
      style: 'mapbox://styles/mapbox/dark-v11',
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      maxBounds: INDIA_MAX_BOUNDS,
    })

    map.addControl(new mapboxgl.NavigationControl({ showCompass: true }), 'top-right')
    mapRef.current = map

    const resizeObserver = new ResizeObserver(() => {
      map.resize()
    })
    resizeObserver.observe(container)

    return () => {
      resizeObserver.disconnect()
      for (const entry of hotspotEntriesRef.current) {
        entry.popup.remove()
        entry.marker.remove()
      }
      hotspotEntriesRef.current = []
      map.remove()
      mapRef.current = null
    }
  }, [])

  // Sync camera flyTo and commercial hotspot markers whenever cityData changes.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return undefined

    isSwitchingPopupRef.current = true
    for (const entry of hotspotEntriesRef.current) {
      entry.popup.remove()
      entry.marker.remove()
    }
    hotspotEntriesRef.current = []
    isSwitchingPopupRef.current = false

    if (!cityData) {
      map.flyTo({
        center: DEFAULT_CENTER,
        zoom: DEFAULT_ZOOM,
        speed: 1.4,
        essential: true,
      })
      return undefined
    }

    map.flyTo({
      center: cityData.coordinates,
      zoom: cityData.zoom || 12,
      speed: 1.4,
      essential: true,
    })

    const nextEntries = (cityData.hotspots || []).map((hotspot) => {
      const markerEl = createMarkerElement(hotspot)
      const popup = new mapboxgl.Popup({
        offset: 18,
        maxWidth: '280px',
        className: 'locentis-mapbox-popup',
      }).setDOMContent(createPopupContent(hotspot))

      const marker = new mapboxgl.Marker({
        element: markerEl,
        anchor: 'center',
      })
        .setLngLat(hotspot.coordinates)
        .setPopup(popup)
        .addTo(map)

      popup.on('open', () => {
        isSwitchingPopupRef.current = true
        for (const other of hotspotEntriesRef.current) {
          if (other.popup !== popup && other.popup.isOpen()) {
            other.popup.remove()
          }
          setMarkerActiveState(other.markerEl, other.popup === popup)
        }
        isSwitchingPopupRef.current = false

        if (focusedHotspotRef.current?.name !== hotspot.name) {
          onSelectHotspotRef.current?.(hotspot)
        }
      })

      popup.on('close', () => {
        setMarkerActiveState(markerEl, false)
        if (
          !isSwitchingPopupRef.current &&
          focusedHotspotRef.current?.name === hotspot.name
        ) {
          onSelectHotspotRef.current?.(null)
        }
      })

      return { hotspot, marker, popup, markerEl }
    })

    hotspotEntriesRef.current = nextEntries

    return () => {
      isSwitchingPopupRef.current = true
      for (const entry of nextEntries) {
        entry.popup.remove()
        entry.marker.remove()
      }
      isSwitchingPopupRef.current = false
    }
  }, [cityData])

  // Fly to focused hotspot and open its popup when changed from charts or map bar.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !cityData) return

    if (!focusedHotspot) {
      isSwitchingPopupRef.current = true
      for (const entry of hotspotEntriesRef.current) {
        if (entry.popup.isOpen()) {
          entry.popup.remove()
        }
        setMarkerActiveState(entry.markerEl, false)
      }
      isSwitchingPopupRef.current = false
      return
    }

    const targetEntry = hotspotEntriesRef.current.find(
      (entry) => entry.hotspot.name === focusedHotspot.name,
    )
    if (!targetEntry) return

    isSwitchingPopupRef.current = true
    for (const entry of hotspotEntriesRef.current) {
      if (entry !== targetEntry && entry.popup.isOpen()) {
        entry.popup.remove()
      }
      setMarkerActiveState(entry.markerEl, entry === targetEntry)
    }
    isSwitchingPopupRef.current = false

    map.flyTo({
      center: targetEntry.hotspot.coordinates,
      zoom: 14,
      speed: 1.4,
      essential: true,
    })

    if (!targetEntry.popup.isOpen()) {
      targetEntry.marker.togglePopup()
    }
  }, [focusedHotspot, cityData])

  const coordinates = cityData?.coordinates
  const formattedCoords = coordinates
    ? `${coordinates[1].toFixed(4)}°, ${coordinates[0].toFixed(4)}°`
    : null

  return (
    <section
      aria-label="Interactive map workspace"
      className="relative flex min-h-[460px] flex-col overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/60 shadow-xl shadow-black/30 lg:sticky lg:top-[8.25rem] lg:h-[calc(100vh-9.75rem)]"
    >
      {/* Mapbox mount node */}
      <div
        ref={mapContainerRef}
        className="absolute inset-0 h-full w-full"
        aria-label="Mapbox interactive city map"
      />

      {/* Top floating legend / active city overlay (kept clear of top-right Mapbox controls) */}
      <div className="pointer-events-none relative z-10 flex flex-wrap items-center gap-2 p-4 pr-14">
        <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-950/85 px-3 py-1.5 text-xs font-medium text-slate-200 shadow-lg backdrop-blur-md">
          {isSearching ? (
            <>
              <Loader2
                className="h-3.5 w-3.5 animate-spin text-emerald-400"
                aria-hidden="true"
              />
              <span>Geocoding target city...</span>
            </>
          ) : (
            <>
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              <span>Mapbox Dark • Live</span>
            </>
          )}
        </div>

        {cityData ? (
          <>
            <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-slate-950/85 px-3 py-1.5 text-xs font-medium text-emerald-300 shadow-lg backdrop-blur-md">
              <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                {cityData.name}
                {cityData.country && cityData.country !== 'Estimated Market Profile'
                  ? `, ${cityData.country}`
                  : ''}
              </span>
              {cityData.isEstimated && (
                <span className="ml-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-300">
                  Estimated
                </span>
              )}
            </div>

            {formattedCoords && (
              <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-teal-500/30 bg-slate-950/85 px-3 py-1.5 font-mono text-[11px] text-teal-300 shadow-lg backdrop-blur-md">
                <Globe2
                  className="h-3.5 w-3.5 shrink-0 text-teal-400"
                  aria-hidden="true"
                />
                <span>{formattedCoords}</span>
              </div>
            )}
          </>
        ) : (
          <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-950/80 px-3 py-1.5 text-xs text-slate-400 backdrop-blur-md">
            <Navigation className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
            <span>Select an Indian Quick Hub or search any Indian city to fly in</span>
          </div>
        )}
      </div>

      {/* Bottom clickable commercial hotspot bar */}
      {cityData?.hotspots?.length > 0 && (
        <div className="pointer-events-none relative z-10 mt-auto p-3.5 sm:p-4">
          <div className="pointer-events-auto rounded-xl border border-slate-800/90 bg-slate-950/90 p-2.5 shadow-2xl backdrop-blur-md">
            <div className="mb-2 flex items-center justify-between gap-2 px-1">
              <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                {cityData.hotspots.length} Commercial Hotspots
              </span>
              <span className="text-[11px] text-slate-400">
                Click a hotspot to inspect
              </span>
            </div>

            <div className="flex gap-1.5 overflow-x-auto pb-0.5">
              {cityData.hotspots.map((hotspot) => {
                const isActive = focusedHotspot?.name === hotspot.name
                return (
                  <button
                    key={hotspot.name}
                    type="button"
                    onClick={() => onSelectHotspot?.(hotspot)}
                    aria-pressed={isActive}
                    className={`flex shrink-0 cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left text-xs transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                      isActive
                        ? 'border-emerald-500/60 bg-emerald-500/15 text-emerald-200 ring-1 ring-emerald-500/30'
                        : 'border-slate-800 bg-slate-900/80 text-slate-300 hover:border-slate-700 hover:bg-slate-800/80 hover:text-slate-100'
                    }`}
                  >
                    <span className="font-medium">{hotspot.name}</span>
                    <span className="rounded bg-slate-950/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-teal-300">
                      {hotspot.opportunityScore}
                    </span>
                  </button>
                )
              })}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

function MapPlaceholderFallback({
  cityData,
  isSearching,
  focusedHotspot,
  onSelectHotspot,
}) {
  const coordinates = cityData?.coordinates
  const formattedCoords = coordinates
    ? `${coordinates[1].toFixed(4)}°, ${coordinates[0].toFixed(4)}°`
    : null

  return (
    <section
      aria-label="Interactive map workspace"
      className="relative flex min-h-[420px] flex-col justify-between overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/60 p-5 shadow-xl shadow-black/30 lg:sticky lg:top-[8.25rem] lg:h-[calc(100vh-9.75rem)]"
    >
      {/* Subtle geospatial grid backdrop */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 opacity-35"
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(51, 65, 85, 0.35) 1px, transparent 1px), linear-gradient(to bottom, rgba(51, 65, 85, 0.35) 1px, transparent 1px)',
          backgroundSize: '36px 36px',
        }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(16,185,129,0.12),transparent_65%)]"
      />

      {/* Top status bar */}
      <div className="relative z-10 flex flex-wrap items-center justify-between gap-2.5">
        <div className="inline-flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-950/80 px-3 py-1.5 text-xs font-medium text-slate-300 backdrop-blur-sm">
          {isSearching ? (
            <>
              <Loader2
                className="h-3.5 w-3.5 animate-spin text-emerald-400"
                aria-hidden="true"
              />
              <span>Preparing city data...</span>
            </>
          ) : (
            <>
              <span className="h-2 w-2 rounded-full bg-amber-400" />
              <span>Mapbox Token Required</span>
            </>
          )}
        </div>

        {cityData && (
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300 backdrop-blur-sm">
              <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                {cityData.name}
                {!cityData.isEstimated ? `, ${cityData.country}` : ''}
              </span>
              {cityData.isEstimated && (
                <span className="ml-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-300">
                  Estimated
                </span>
              )}
            </div>

            {formattedCoords && (
              <div className="inline-flex items-center gap-1.5 rounded-full border border-teal-500/30 bg-slate-950/85 px-3 py-1.5 font-mono text-[11px] text-teal-300 backdrop-blur-sm">
                <Globe2
                  className="h-3.5 w-3.5 shrink-0 text-teal-400"
                  aria-hidden="true"
                />
                <span>{formattedCoords}</span>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Centered token setup instruction card */}
      <div className="relative z-10 my-auto flex items-center justify-center py-8">
        <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-950/90 p-7 text-center shadow-2xl shadow-black/50 backdrop-blur-md">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-emerald-500/30 bg-gradient-to-br from-emerald-500/20 to-teal-500/10 text-emerald-400">
            <Map className="h-7 w-7" aria-hidden="true" />
          </div>

          <h2 className="text-lg font-semibold tracking-tight text-slate-100">
            Interactive Map Canvas — Ready for Mapbox
          </h2>

          <div className="mt-4 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3.5 text-left">
            <div className="flex items-start gap-2.5">
              <KeyRound
                className="mt-0.5 h-4 w-4 shrink-0 text-amber-300"
                aria-hidden="true"
              />
              <div className="text-xs leading-relaxed text-slate-300">
                <p className="font-medium text-amber-200">
                  Enable interactive Mapbox GL JS maps &amp; live geocoding
                </p>
                <p className="mt-1 text-slate-400">
                  Add{' '}
                  <code className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[11px] text-emerald-300">
                    VITE_MAPBOX_TOKEN=your_token
                  </code>{' '}
                  to a <code className="font-mono text-slate-200">.env</code>{' '}
                  file in the project root and restart Vite.
                </p>
              </div>
            </div>
          </div>

          {cityData && (
            <>
              <div className="mt-4 inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-1 text-xs font-medium text-emerald-300">
                <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {cityData.hotspots.length} Commercial Hotspots Loaded — Ready
                  for Mapbox
                </span>
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-center gap-1.5">
                {cityData.hotspots.map((hotspot) => {
                  const isActive = focusedHotspot?.name === hotspot.name
                  return (
                    <button
                      key={hotspot.name}
                      type="button"
                      onClick={() => onSelectHotspot?.(hotspot)}
                      aria-pressed={isActive}
                      className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] transition ${
                        isActive
                          ? 'border-emerald-500/60 bg-emerald-500/15 text-emerald-200'
                          : 'border-slate-800 bg-slate-900/90 text-slate-300 hover:border-slate-700 hover:text-slate-100'
                      }`}
                    >
                      {hotspot.name}
                    </button>
                  )
                })}
              </div>
            </>
          )}

          <div className="mt-5 flex items-center justify-center gap-4 border-t border-slate-800/80 pt-4 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
              Spatial Layers Ready
            </span>
            <span aria-hidden="true" className="text-slate-700">
              •
            </span>
            <span>Dark Slate Cartography</span>
          </div>
        </div>
      </div>

      {/* Bottom coordinate footer */}
      <div className="relative z-10 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <span>Locentis 3-Layer Architecture • Map Service Ready</span>
        <span className="font-mono text-[11px] text-slate-500">
          {cityData
            ? `QUERY: ${cityData.name.toUpperCase()} • ZOOM ${cityData.zoom}`
            : 'NO CITY SELECTED'}
        </span>
      </div>
    </section>
  )
}
