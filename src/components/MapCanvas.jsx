import { useEffect, useRef, useState } from 'react'
import mapboxgl from 'mapbox-gl'
import 'mapbox-gl/dist/mapbox-gl.css'
import {
  BookmarkCheck,
  BookmarkPlus,
  Crosshair,
  FileText,
  Globe2,
  Hexagon,
  KeyRound,
  Layers,
  Loader2,
  Map as MapIcon,
  MapPin,
  Navigation,
  Sparkles,
  X,
} from 'lucide-react'
import { getMapboxToken, hasMapboxToken } from '../services/mapService.js'
import { BUSINESS_CATEGORIES } from '../constants/categories.js'

const DEFAULT_CENTER = [78.9629, 22.5937]
const DEFAULT_ZOOM = 4.2
const INDIA_MAX_BOUNDS = [
  [66.0, 5.5],
  [99.0, 38.5],
]

const SERVICE_MODES = [
  { id: 'walk_in', label: 'Walk-In' },
  { id: 'delivery', label: 'Delivery' },
]

const RADIUS_OPTIONS = [
  { value: 500, label: '500m' },
  { value: 1000, label: '1 km' },
  { value: 2000, label: '2 km' },
]

const TRAVEL_TIME_OPTIONS = [
  { value: 10, label: '10 min' },
  { value: 15, label: '15 min' },
  { value: 20, label: '20 min' },
]

const LAYER_CONTROLS = [
  { key: 'competitors', label: 'Competitors', dotCls: 'bg-rose-400' },
  { key: 'anchors', label: 'Anchors', dotCls: 'bg-emerald-400' },
  { key: 'synergy', label: 'Synergy', dotCls: 'bg-cyan-400' },
  { key: 'heatmap', label: 'Heatmap', dotCls: 'bg-amber-400' },
]

const BUCKET_LABELS = {
  competitors: 'Competitor',
  demand_anchors: 'Demand Anchor',
  complementary: 'Complementary',
}

const CATCHMENT_SOURCE_ID = 'locentis-catchment-src'
const CATCHMENT_FILL_ID = 'locentis-catchment-fill'
const CATCHMENT_LINE_ID = 'locentis-catchment-outline'
const POIS_SOURCE_ID = 'locentis-pois-src'
const POIS_HEATMAP_ID = 'locentis-pois-heatmap'
const POIS_CIRCLE_ID = 'locentis-pois-circles'

// Grounded claim evidence highlight GeoJSON sources & layers
const EVIDENCE_CATCHMENT_SOURCE_ID = 'evidence-catchment-source'
const EVIDENCE_CATCHMENT_LINE_ID = 'evidence-catchment-line'
const EVIDENCE_QUADRANT_SOURCE_ID = 'evidence-quadrant-source'
const EVIDENCE_QUADRANT_FILL_ID = 'evidence-quadrant-fill'
const EVIDENCE_QUADRANT_LINE_ID = 'evidence-quadrant-line'
const EVIDENCE_LINES_SOURCE_ID = 'evidence-lines-source'
const EVIDENCE_LINES_LAYER_ID = 'evidence-lines-layer'
const EVIDENCE_POIS_SOURCE_ID = 'evidence-pois-source'
const EVIDENCE_POIS_HALO_ID = 'evidence-pois-halo'
const EVIDENCE_POIS_DOT_ID = 'evidence-pois-dot'
const EVIDENCE_POIS_LABEL_ID = 'evidence-pois-label'
const EVIDENCE_PIN_SOURCE_ID = 'evidence-pin-source'
const EVIDENCE_PIN_RING_ID = 'evidence-pin-ring'

// Phase 5 H3 hexagonal choropleth GeoJSON sources & layers
const H3_HEX_SOURCE_ID = 'h3-hex-source'
const H3_HEX_FILL_ID = 'h3-hex-fill'
const H3_HEX_OUTLINE_ID = 'h3-hex-outline'
const H3_HEX_TOP10_OUTLINE_ID = 'h3-hex-top10-outline'
const H3_HEX_SELECTED_OUTLINE_ID = 'h3-hex-selected-outline'
const H3_CENTROIDS_SOURCE_ID = 'h3-hex-centroids-source'
const H3_RANK_LABELS_ID = 'h3-hex-rank-labels'

const PIN_LAYER_IDS = [
  CATCHMENT_FILL_ID,
  CATCHMENT_LINE_ID,
  POIS_CIRCLE_ID,
  EVIDENCE_CATCHMENT_LINE_ID,
  EVIDENCE_QUADRANT_FILL_ID,
  EVIDENCE_QUADRANT_LINE_ID,
  EVIDENCE_LINES_LAYER_ID,
  EVIDENCE_PIN_RING_ID,
  EVIDENCE_POIS_HALO_ID,
  EVIDENCE_POIS_DOT_ID,
  EVIDENCE_POIS_LABEL_ID,
]

const H3_LAYER_IDS = [
  H3_HEX_FILL_ID,
  H3_HEX_OUTLINE_ID,
  H3_HEX_TOP10_OUTLINE_ID,
  H3_HEX_SELECTED_OUTLINE_ID,
  H3_RANK_LABELS_ID,
]

const DISCOVERY_CITY_VIEWPORTS = {
  lucknow: { center: [80.9462, 26.8467], zoom: 11.7, label: 'Lucknow' },
  jaipur: { center: [75.7873, 26.9124], zoom: 11.7, label: 'Jaipur' },
}

const DISCOVERY_BUDGET_LABELS = {
  within_budget: 'Within Budget',
  stretch_budget: 'Stretch (+15%)',
  over_budget: 'Over Budget',
  no_budget_set: 'No Cap',
}

const QUADRANT_BEARING_RANGES = {
  NE: [0, 90],
  SE: [90, 180],
  SW: [180, 270],
  NW: [270, 360],
}

function projectDestination(lng, lat, bearingDeg, distanceM) {
  const earthRadiusM = 6371000
  const latRad = (lat * Math.PI) / 180
  const lngRad = (lng * Math.PI) / 180
  const angularDistance = distanceM / earthRadiusM
  const bearing = (bearingDeg * Math.PI) / 180

  const destLat = Math.asin(
    Math.sin(latRad) * Math.cos(angularDistance) +
      Math.cos(latRad) * Math.sin(angularDistance) * Math.cos(bearing),
  )
  const destLng =
    lngRad +
    Math.atan2(
      Math.sin(bearing) * Math.sin(angularDistance) * Math.cos(latRad),
      Math.cos(angularDistance) - Math.sin(latRad) * Math.sin(destLat),
    )

  return [
    Number(((destLng * 180) / Math.PI).toFixed(6)),
    Number(((destLat * 180) / Math.PI).toFixed(6)),
  ]
}

function buildQuadrantWedgeFeature(lng, lat, radiusM, quadrant, steps = 28) {
  const range = QUADRANT_BEARING_RANGES[quadrant]
  if (!range) return null
  const [startDeg, endDeg] = range
  const ring = [[Number(lng.toFixed(6)), Number(lat.toFixed(6))]]
  for (let i = 0; i <= steps; i += 1) {
    const deg = startDeg + ((endDeg - startDeg) * i) / steps
    ring.push(projectDestination(lng, lat, deg, radiusM))
  }
  ring.push([Number(lng.toFixed(6)), Number(lat.toFixed(6))])
  return {
    type: 'Feature',
    properties: { quadrant },
    geometry: {
      type: 'Polygon',
      coordinates: [ring],
    },
  }
}

function buildEvidenceGeoJsonData({
  activeEvidence,
  targetCoords,
  scanRadius,
  serviceMode,
  travelTimeMin,
  siteAnalysis,
}) {
  const empty = { type: 'FeatureCollection', features: [] }
  if (!activeEvidence) {
    return {
      catchment: empty,
      quadrants: empty,
      lines: empty,
      pois: empty,
      pins: empty,
      focusPoints: [],
    }
  }

  const originLat = targetCoords?.lat ?? siteAnalysis?.location?.lat
  const originLng = targetCoords?.lng ?? siteAnalysis?.location?.lng
  const activeRadiusM =
    siteAnalysis?.catchment?.radius_m ||
    (serviceMode === 'delivery' ? Math.round(travelTimeMin * 133.3) : scanRadius)

  const poiIndex = new Map()
  if (siteAnalysis?.pois) {
    for (const bucketKey of ['competitors', 'demand_anchors', 'complementary']) {
      for (const poi of siteAnalysis.pois[bucketKey] || []) {
        poiIndex.set(poi.id, poi)
      }
    }
  }

  const highlightedPoisMap = new Map()
  const quadrantSet = new Set()
  const pinPointsMap = new Map()
  let highlightCatchment = false

  for (const anchor of activeEvidence.anchors || []) {
    const tType = anchor.target_type
    if (tType === 'poi' || tType === 'poi_group') {
      const ids = Array.isArray(anchor.poi_ids) ? anchor.poi_ids : []
      let resolvedAny = false
      for (const pid of ids) {
        const poi = poiIndex.get(pid)
        if (poi) {
          resolvedAny = true
          highlightedPoisMap.set(poi.id, poi)
        }
      }
      if (!resolvedAny && anchor.lat != null && anchor.lng != null) {
        const key = `${anchor.lat}:${anchor.lng}`
        highlightedPoisMap.set(key, {
          id: key,
          name: anchor.label || 'Evidence POI',
          lat: anchor.lat,
          lng: anchor.lng,
          distance_m: 0,
        })
      }
    } else if (tType === 'quadrant' && anchor.quadrant) {
      quadrantSet.add(anchor.quadrant)
    } else if (tType === 'catchment') {
      highlightCatchment = true
    } else if (tType === 'pin' && originLat != null && originLng != null) {
      pinPointsMap.set(`${originLat}:${originLng}`, {
        lat: originLat,
        lng: originLng,
        label: anchor.label || 'Target Pin',
      })
    } else if (tType === 'document') {
      const docLat = anchor.lat ?? originLat
      const docLng = anchor.lng ?? originLng
      if (docLat != null && docLng != null) {
        pinPointsMap.set(`${docLat}:${docLng}`, {
          lat: docLat,
          lng: docLng,
          label: anchor.label || 'Local Zoning Digest',
        })
      }
    }
  }

  const poiFeatures = []
  const lineFeatures = []
  const focusPoints = []

  if (originLat != null && originLng != null) {
    focusPoints.push([originLng, originLat])
  }

  for (const poi of highlightedPoisMap.values()) {
    const rawName = String(poi.name || 'POI')
    const shortName = rawName.length > 26 ? `${rawName.slice(0, 25)}…` : rawName
    const distPart =
      poi.distance_m != null && Number(poi.distance_m) > 0
        ? `${Math.round(Number(poi.distance_m))}m • `
        : ''
    poiFeatures.push({
      type: 'Feature',
      properties: {
        id: poi.id,
        label: `${distPart}${shortName}`,
      },
      geometry: {
        type: 'Point',
        coordinates: [poi.lng, poi.lat],
      },
    })
    focusPoints.push([poi.lng, poi.lat])

    if (originLat != null && originLng != null) {
      lineFeatures.push({
        type: 'Feature',
        properties: { id: `line-${poi.id}` },
        geometry: {
          type: 'LineString',
          coordinates: [
            [originLng, originLat],
            [poi.lng, poi.lat],
          ],
        },
      })
    }
  }

  const quadrantFeatures = []
  if (originLat != null && originLng != null) {
    for (const qDir of quadrantSet) {
      const wedge = buildQuadrantWedgeFeature(originLng, originLat, activeRadiusM, qDir)
      if (wedge) {
        quadrantFeatures.push(wedge)
        const midBearing =
          0.5 * (QUADRANT_BEARING_RANGES[qDir][0] + QUADRANT_BEARING_RANGES[qDir][1])
        focusPoints.push(projectDestination(originLng, originLat, midBearing, activeRadiusM * 0.7))
      }
    }
  }

  let catchmentData = empty
  if (highlightCatchment && originLat != null && originLng != null) {
    if (siteAnalysis?.catchment?.polygon) {
      catchmentData = {
        type: 'FeatureCollection',
        features: [
          {
            type: 'Feature',
            properties: { mode: siteAnalysis.catchment.mode },
            geometry: siteAnalysis.catchment.polygon,
          },
        ],
      }
    } else {
      catchmentData = buildCatchmentGeoJson(originLng, originLat, activeRadiusM)
    }
  }

  const pinFeatures = []
  for (const pt of pinPointsMap.values()) {
    pinFeatures.push({
      type: 'Feature',
      properties: { label: pt.label },
      geometry: {
        type: 'Point',
        coordinates: [pt.lng, pt.lat],
      },
    })
    focusPoints.push([pt.lng, pt.lat])
  }

  return {
    catchment: catchmentData,
    quadrants: { type: 'FeatureCollection', features: quadrantFeatures },
    lines: { type: 'FeatureCollection', features: lineFeatures },
    pois: { type: 'FeatureCollection', features: poiFeatures },
    pins: { type: 'FeatureCollection', features: pinFeatures },
    focusPoints,
  }
}

/**
 * Generates a 64-vertex geodesic GeoJSON circle polygon around (lng, lat).
 */
function buildCatchmentGeoJson(lng, lat, radiusM, vertices = 64) {
  const earthRadiusM = 6371000
  const latRad = (lat * Math.PI) / 180
  const lngRad = (lng * Math.PI) / 180
  const angularDistance = radiusM / earthRadiusM

  const coordinates = []
  for (let i = 0; i <= vertices; i += 1) {
    const bearing = (2 * Math.PI * i) / vertices
    const destLat = Math.asin(
      Math.sin(latRad) * Math.cos(angularDistance) +
        Math.cos(latRad) * Math.sin(angularDistance) * Math.cos(bearing),
    )
    const destLng =
      lngRad +
      Math.atan2(
        Math.sin(bearing) * Math.sin(angularDistance) * Math.cos(latRad),
        Math.cos(angularDistance) - Math.sin(latRad) * Math.sin(destLat),
      )
    coordinates.push([
      Number(((destLng * 180) / Math.PI).toFixed(6)),
      Number(((destLat * 180) / Math.PI).toFixed(6)),
    ])
  }

  return {
    type: 'FeatureCollection',
    features: [
      {
        type: 'Feature',
        properties: { radius_m: radiusM },
        geometry: {
          type: 'Polygon',
          coordinates: [coordinates],
        },
      },
    ],
  }
}

function buildPoisGeoJson(siteAnalysis) {
  if (!siteAnalysis?.pois) {
    return { type: 'FeatureCollection', features: [] }
  }

  const bucketWeight = {
    demand_anchors: 1.3,
    complementary: 1.0,
    competitors: 0.9,
  }

  const allPois = [
    ...(siteAnalysis.pois.competitors || []),
    ...(siteAnalysis.pois.demand_anchors || []),
    ...(siteAnalysis.pois.complementary || []),
  ]

  return {
    type: 'FeatureCollection',
    features: allPois.map((poi) => ({
      type: 'Feature',
      properties: {
        id: poi.id,
        name: poi.name,
        bucket: poi.bucket,
        osm_type: poi.osm_type,
        distance_m: poi.distance_m,
        weight: bucketWeight[poi.bucket] || 1.0,
      },
      geometry: {
        type: 'Point',
        coordinates: [poi.lng, poi.lat],
      },
    })),
  }
}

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

function createTargetPinElement() {
  const wrap = document.createElement('div')
  wrap.setAttribute('aria-label', 'Target scan location pin')
  wrap.style.cssText =
    'width:22px;height:22px;border-radius:9999px;background:rgba(255,255,255,0.18);border:2px solid #34d399;display:flex;align-items:center;justify-content:center;box-shadow:0 0 16px rgba(52,211,153,0.7);pointer-events:none;'

  const dot = document.createElement('span')
  dot.style.cssText =
    'width:8px;height:8px;border-radius:9999px;background:#ffffff;'
  wrap.appendChild(dot)
  return wrap
}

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

function createPoiPopupContent(props) {
  const root = document.createElement('div')
  root.style.cssText = 'min-width:190px;max-width:240px;font-family:inherit;'

  const topRow = document.createElement('div')
  topRow.style.cssText =
    'display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:5px;padding-right:16px;'

  const bucket = String(props.bucket || 'complementary')
  const badgeColor =
    bucket === 'competitors'
      ? '#fda4af'
      : bucket === 'demand_anchors'
        ? '#6ee7b7'
        : '#67e8f9'

  const badge = document.createElement('span')
  badge.textContent = BUCKET_LABELS[bucket] || bucket
  badge.style.cssText = `font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:${badgeColor};`

  const dist = document.createElement('span')
  dist.textContent = `${Math.round(Number(props.distance_m || 0))} m`
  dist.style.cssText = 'font-size:11px;font-weight:600;color:#cbd5e1;'

  topRow.appendChild(badge)
  topRow.appendChild(dist)

  const title = document.createElement('h4')
  title.textContent = String(props.name || 'OSM Point of Interest')
  title.style.cssText =
    'margin:0 0 3px 0;font-size:12.5px;font-weight:600;line-height:1.3;color:#f8fafc;'

  const osmTag = document.createElement('p')
  osmTag.textContent = String(props.osm_type || '').replace(':', ' = ')
  osmTag.style.cssText =
    'margin:0;font-family:monospace;font-size:10.5px;color:#94a3b8;'

  root.appendChild(topRow)
  root.appendChild(title)
  root.appendChild(osmTag)

  return root
}

function syncGeoJsonLayers(
  map,
  { targetCoords, scanRadius, serviceMode, travelTimeMin, siteAnalysis, layerToggles },
) {
  const isDeliveryGeo =
    Boolean(siteAnalysis?.catchment?.polygon) || serviceMode === 'delivery'

  const catchmentSrc = map.getSource(CATCHMENT_SOURCE_ID)
  if (catchmentSrc) {
    if (siteAnalysis?.catchment?.polygon) {
      catchmentSrc.setData({
        type: 'FeatureCollection',
        features: [
          {
            type: 'Feature',
            properties: { mode: siteAnalysis.catchment.mode },
            geometry: siteAnalysis.catchment.polygon,
          },
        ],
      })
    } else if (targetCoords) {
      const previewRadius =
        serviceMode === 'delivery'
          ? Math.round(travelTimeMin * 133.3)
          : scanRadius
      catchmentSrc.setData(
        buildCatchmentGeoJson(targetCoords.lng, targetCoords.lat, previewRadius),
      )
    } else {
      catchmentSrc.setData({ type: 'FeatureCollection', features: [] })
    }
  }

  if (map.getLayer(CATCHMENT_FILL_ID)) {
    map.setPaintProperty(
      CATCHMENT_FILL_ID,
      'fill-color',
      isDeliveryGeo ? '#06b6d4' : '#10b981',
    )
    map.setPaintProperty(
      CATCHMENT_FILL_ID,
      'fill-opacity',
      isDeliveryGeo ? 0.14 : 0.1,
    )
  }

  if (map.getLayer(CATCHMENT_LINE_ID)) {
    map.setPaintProperty(
      CATCHMENT_LINE_ID,
      'line-color',
      isDeliveryGeo ? '#22d3ee' : '#34d399',
    )
    map.setPaintProperty(
      CATCHMENT_LINE_ID,
      'line-width',
      isDeliveryGeo ? 2 : 1.75,
    )
    map.setPaintProperty(
      CATCHMENT_LINE_ID,
      'line-dasharray',
      isDeliveryGeo ? [1, 0] : [2, 2],
    )
  }

  const poisSrc = map.getSource(POIS_SOURCE_ID)
  if (poisSrc) {
    poisSrc.setData(buildPoisGeoJson(siteAnalysis))
  }

  if (map.getLayer(POIS_CIRCLE_ID)) {
    const activeBuckets = []
    if (layerToggles.competitors) activeBuckets.push('competitors')
    if (layerToggles.anchors) activeBuckets.push('demand_anchors')
    if (layerToggles.synergy) activeBuckets.push('complementary')
    map.setFilter(POIS_CIRCLE_ID, [
      'in',
      ['get', 'bucket'],
      ['literal', activeBuckets],
    ])
  }

  if (map.getLayer(POIS_HEATMAP_ID)) {
    map.setLayoutProperty(
      POIS_HEATMAP_ID,
      'visibility',
      layerToggles.heatmap ? 'visible' : 'none',
    )
  }
}

function buildTop10CentroidGeoJson(hexGridData) {
  const features = []
  for (const feat of hexGridData?.features || []) {
    const props = feat?.properties || {}
    if (!props.is_top_10 || props.rank == null) continue
    if (props.center_lng == null || props.center_lat == null) continue
    features.push({
      type: 'Feature',
      properties: {
        hex_id: props.hex_id,
        rank: props.rank,
        rankLabel: `#${props.rank}`,
      },
      geometry: {
        type: 'Point',
        coordinates: [Number(props.center_lng), Number(props.center_lat)],
      },
    })
  }
  return { type: 'FeatureCollection', features }
}

function createHexHoverPopupContent(props) {
  const root = document.createElement('div')
  root.style.cssText = 'min-width:205px;max-width:255px;font-family:inherit;'

  const topRow = document.createElement('div')
  topRow.style.cssText =
    'display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px;'

  const rankBadge = document.createElement('span')
  rankBadge.textContent = props.is_top_10 ? `Top #${props.rank}` : 'H3 Cell'
  rankBadge.style.cssText = props.is_top_10
    ? 'font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;color:#6ee7b7;'
    : 'font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:#94a3b8;'

  const scoreChip = document.createElement('span')
  scoreChip.textContent = `LVI ${Number(props.viability_score || 0).toFixed(1)} (${props.grade || '-'})`
  scoreChip.style.cssText = 'font-size:11px;font-weight:700;color:#fbbf24;'

  topRow.appendChild(rankBadge)
  topRow.appendChild(scoreChip)

  const title = document.createElement('h4')
  title.textContent = String(props.locality_label || props.hex_id || 'Area')
  title.style.cssText =
    'margin:0 0 4px 0;font-size:12.5px;font-weight:600;line-height:1.3;color:#f8fafc;'

  const rentRow = document.createElement('p')
  const monthlyRent = Math.round(Number(props.effective_monthly_rent_inr || 0)).toLocaleString('en-IN')
  const fitLabel = DISCOVERY_BUDGET_LABELS[props.budget_fit] || String(props.budget_fit || '')
  rentRow.textContent = `₹${monthlyRent}/mo • ${fitLabel}`
  rentRow.style.cssText = 'margin:0;font-size:11px;color:#cbd5e1;'

  root.appendChild(topRow)
  root.appendChild(title)
  root.appendChild(rentRow)

  return root
}

function syncH3ChoroplethLayers(
  map,
  { workspaceMode, hexGridData, selectedHexId, layerToggles },
) {
  const isDiscover = workspaceMode === 'discover'

  for (const layerId of PIN_LAYER_IDS) {
    if (map.getLayer(layerId)) {
      map.setLayoutProperty(layerId, 'visibility', isDiscover ? 'none' : 'visible')
    }
  }
  if (map.getLayer(POIS_HEATMAP_ID)) {
    map.setLayoutProperty(
      POIS_HEATMAP_ID,
      'visibility',
      !isDiscover && layerToggles?.heatmap ? 'visible' : 'none',
    )
  }

  for (const h3LayerId of H3_LAYER_IDS) {
    if (map.getLayer(h3LayerId)) {
      map.setLayoutProperty(h3LayerId, 'visibility', isDiscover ? 'visible' : 'none')
    }
  }

  const hexSrc = map.getSource(H3_HEX_SOURCE_ID)
  const centroidsSrc = map.getSource(H3_CENTROIDS_SOURCE_ID)

  if (!isDiscover) {
    if (hexSrc) hexSrc.setData({ type: 'FeatureCollection', features: [] })
    if (centroidsSrc) centroidsSrc.setData({ type: 'FeatureCollection', features: [] })
    return
  }

  if (hexSrc) {
    hexSrc.setData(
      hexGridData?.features
        ? { type: 'FeatureCollection', features: hexGridData.features }
        : { type: 'FeatureCollection', features: [] },
    )
  }
  if (centroidsSrc) {
    centroidsSrc.setData(buildTop10CentroidGeoJson(hexGridData))
  }
  if (map.getLayer(H3_HEX_SELECTED_OUTLINE_ID)) {
    map.setFilter(H3_HEX_SELECTED_OUTLINE_ID, [
      '==',
      ['get', 'hex_id'],
      selectedHexId || '',
    ])
  }
}

function syncEvidenceGeoJsonLayers(map, layerParams, { fitCamera = false } = {}) {
  const data = buildEvidenceGeoJsonData(layerParams)
  const sources = [
    [EVIDENCE_CATCHMENT_SOURCE_ID, data.catchment],
    [EVIDENCE_QUADRANT_SOURCE_ID, data.quadrants],
    [EVIDENCE_LINES_SOURCE_ID, data.lines],
    [EVIDENCE_POIS_SOURCE_ID, data.pois],
    [EVIDENCE_PIN_SOURCE_ID, data.pins],
  ]

  for (const [srcId, fc] of sources) {
    const src = map.getSource(srcId)
    if (src) {
      src.setData(fc)
    }
  }

  if (fitCamera && data.focusPoints.length > 0) {
    const currentBounds = map.getBounds()
    const hasOutOfView = data.focusPoints.some(
      ([lng, lat]) => !currentBounds.contains([lng, lat]),
    )
    if (hasOutOfView || data.focusPoints.length > 1) {
      const bounds = new mapboxgl.LngLatBounds()
      for (const pt of data.focusPoints) {
        bounds.extend(pt)
      }
      if (!bounds.isEmpty()) {
        const sw = bounds.getSouthWest()
        const ne = bounds.getNorthEast()
        const span = Math.abs(ne.lng - sw.lng) + Math.abs(ne.lat - sw.lat)
        if (span > 0.0005) {
          map.fitBounds(bounds, {
            padding: { top: 135, bottom: 185, left: 65, right: 65 },
            maxZoom: 15,
            duration: 650,
          })
        } else {
          map.easeTo({ center: data.focusPoints[0], duration: 550 })
        }
      }
    }
  }
}

/**
 * Interactive Mapbox GL JS workspace displaying India city centers, click-anywhere
 * spatial scanning, geodesic catchment circles, live OSM POI & heatmap layers, and hotspots.
 *
 * @param {object} props
 * @param {object | null} props.cityData
 * @param {boolean} [props.isSearching=false]
 * @param {object | null} [props.focusedHotspot=null]
 * @param {(hotspot: object | null) => void} [props.onSelectHotspot]
 * @param {string} props.scanCategory
 * @param {(category: string) => void} props.onScanCategoryChange
 * @param {number} props.scanRadius
 * @param {(radius: number) => void} props.onScanRadiusChange
 * @param {{ lat: number, lng: number } | null} props.targetCoords
 * @param {(coords: { lat: number, lng: number }) => void} props.onScanLocation
 * @param {object | null} props.siteAnalysis
 * @param {boolean} [props.isAnalyzingSite=false]
 * @param {Error | null} [props.siteAnalysisError=null]
 */
export default function MapCanvas({
  cityData,
  isSearching = false,
  focusedHotspot = null,
  onSelectHotspot,
  scanCategory,
  onScanCategoryChange,
  serviceMode = 'walk_in',
  onServiceModeChange,
  scanRadius,
  onScanRadiusChange,
  travelTimeMin = 15,
  onTravelTimeChange,
  targetCoords,
  onScanLocation,
  siteAnalysis,
  activeEvidence = null,
  onClearEvidence,
  isAnalyzingSite = false,
  siteAnalysisError = null,
  workspaceMode = 'pin',
  discoveryCity = 'lucknow',
  discoveryCategory = 'cafe_fnb',
  hexGridData = null,
  isDiscovering = false,
  selectedHexId = null,
  onSelectHex,
  onShortlistHex,
  onInspectHex,
  shortlistingHexId = null,
  shortlistedHexIds = new Set(),
}) {
  const [layerToggles, setLayerToggles] = useState({
    competitors: true,
    anchors: true,
    synergy: true,
    heatmap: true,
  })

  const toggleLayer = (key) => {
    setLayerToggles((prev) => ({ ...prev, [key]: !prev[key] }))
  }

  const mapboxReady = hasMapboxToken()

  if (!mapboxReady) {
    return (
      <MapPlaceholderFallback
        cityData={cityData}
        isSearching={isSearching}
        focusedHotspot={focusedHotspot}
        onSelectHotspot={onSelectHotspot}
        scanCategory={scanCategory}
        onScanCategoryChange={onScanCategoryChange}
        serviceMode={serviceMode}
        onServiceModeChange={onServiceModeChange}
        scanRadius={scanRadius}
        onScanRadiusChange={onScanRadiusChange}
        travelTimeMin={travelTimeMin}
        onTravelTimeChange={onTravelTimeChange}
        layerToggles={layerToggles}
        onToggleLayer={toggleLayer}
        targetCoords={targetCoords}
        siteAnalysis={siteAnalysis}
        activeEvidence={activeEvidence}
        onClearEvidence={onClearEvidence}
        isAnalyzingSite={isAnalyzingSite}
        siteAnalysisError={siteAnalysisError}
        workspaceMode={workspaceMode}
        discoveryCity={discoveryCity}
        discoveryCategory={discoveryCategory}
        hexGridData={hexGridData}
        isDiscovering={isDiscovering}
        selectedHexId={selectedHexId}
        onSelectHex={onSelectHex}
        onShortlistHex={onShortlistHex}
        onInspectHex={onInspectHex}
        shortlistingHexId={shortlistingHexId}
        shortlistedHexIds={shortlistedHexIds}
      />
    )
  }

  return (
    <LiveMapboxCanvas
      cityData={cityData}
      isSearching={isSearching}
      focusedHotspot={focusedHotspot}
      onSelectHotspot={onSelectHotspot}
      scanCategory={scanCategory}
      onScanCategoryChange={onScanCategoryChange}
      serviceMode={serviceMode}
      onServiceModeChange={onServiceModeChange}
      scanRadius={scanRadius}
      onScanRadiusChange={onScanRadiusChange}
      travelTimeMin={travelTimeMin}
      onTravelTimeChange={onTravelTimeChange}
      layerToggles={layerToggles}
      onToggleLayer={toggleLayer}
      targetCoords={targetCoords}
      onScanLocation={onScanLocation}
      siteAnalysis={siteAnalysis}
      activeEvidence={activeEvidence}
      onClearEvidence={onClearEvidence}
      isAnalyzingSite={isAnalyzingSite}
      siteAnalysisError={siteAnalysisError}
      workspaceMode={workspaceMode}
      discoveryCity={discoveryCity}
      discoveryCategory={discoveryCategory}
      hexGridData={hexGridData}
      isDiscovering={isDiscovering}
      selectedHexId={selectedHexId}
      onSelectHex={onSelectHex}
      onShortlistHex={onShortlistHex}
      onInspectHex={onInspectHex}
      shortlistingHexId={shortlistingHexId}
      shortlistedHexIds={shortlistedHexIds}
    />
  )
}

function LiveMapboxCanvas({
  cityData,
  isSearching,
  focusedHotspot,
  onSelectHotspot,
  scanCategory,
  onScanCategoryChange,
  serviceMode,
  onServiceModeChange,
  scanRadius,
  onScanRadiusChange,
  travelTimeMin,
  onTravelTimeChange,
  layerToggles,
  onToggleLayer,
  targetCoords,
  onScanLocation,
  siteAnalysis,
  activeEvidence,
  onClearEvidence,
  isAnalyzingSite,
  siteAnalysisError,
  workspaceMode,
  discoveryCity,
  discoveryCategory,
  hexGridData,
  isDiscovering,
  selectedHexId,
  onSelectHex,
  onShortlistHex,
  onInspectHex,
  shortlistingHexId,
  shortlistedHexIds,
}) {
  const mapContainerRef = useRef(null)
  const mapRef = useRef(null)
  const styleLoadedRef = useRef(false)
  const hotspotEntriesRef = useRef([])
  const targetMarkerRef = useRef(null)
  const poiPopupRef = useRef(null)
  const hexHoverPopupRef = useRef(null)

  const focusedHotspotRef = useRef(focusedHotspot)
  const onSelectHotspotRef = useRef(onSelectHotspot)
  const onScanLocationRef = useRef(onScanLocation)
  const onSelectHexRef = useRef(onSelectHex)
  const workspaceModeRef = useRef(workspaceMode)
  const isSwitchingPopupRef = useRef(false)
  const latestLayerStateRef = useRef({
    targetCoords,
    scanRadius,
    serviceMode,
    travelTimeMin,
    siteAnalysis,
    activeEvidence,
    layerToggles,
    workspaceMode,
    hexGridData,
    selectedHexId,
  })

  useEffect(() => {
    focusedHotspotRef.current = focusedHotspot
    onSelectHotspotRef.current = onSelectHotspot
    onScanLocationRef.current = onScanLocation
    onSelectHexRef.current = onSelectHex
    workspaceModeRef.current = workspaceMode
  }, [focusedHotspot, onSelectHotspot, onScanLocation, onSelectHex, workspaceMode])

  useEffect(() => {
    latestLayerStateRef.current = {
      targetCoords,
      scanRadius,
      serviceMode,
      travelTimeMin,
      siteAnalysis,
      activeEvidence,
      layerToggles,
      workspaceMode,
      hexGridData,
      selectedHexId,
    }
  }, [
    targetCoords,
    scanRadius,
    serviceMode,
    travelTimeMin,
    siteAnalysis,
    activeEvidence,
    layerToggles,
    workspaceMode,
    hexGridData,
    selectedHexId,
  ])

  useEffect(() => {
    if (!activeEvidence) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClearEvidence?.()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [activeEvidence, onClearEvidence])

  // Initialize Mapbox GL JS instance, GeoJSON layers, and click-to-scan listeners.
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

    map.on('load', () => {
      styleLoadedRef.current = true

      map.addSource(CATCHMENT_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })

      map.addLayer({
        id: CATCHMENT_FILL_ID,
        type: 'fill',
        source: CATCHMENT_SOURCE_ID,
        paint: {
          'fill-color': '#10b981',
          'fill-opacity': 0.1,
        },
      })

      map.addLayer({
        id: CATCHMENT_LINE_ID,
        type: 'line',
        source: CATCHMENT_SOURCE_ID,
        paint: {
          'line-color': '#34d399',
          'line-width': 1.75,
          'line-dasharray': [2, 2],
        },
      })

      map.addSource(POIS_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })

      map.addLayer({
        id: POIS_HEATMAP_ID,
        type: 'heatmap',
        source: POIS_SOURCE_ID,
        maxzoom: 16,
        paint: {
          'heatmap-weight': ['coalesce', ['get', 'weight'], 1],
          'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 10, 0.8, 15, 1.8],
          'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 10, 14, 15, 28],
          'heatmap-opacity': 0.55,
          'heatmap-color': [
            'interpolate',
            ['linear'],
            ['heatmap-density'],
            0,
            'rgba(245, 158, 11, 0)',
            0.25,
            'rgba(245, 158, 11, 0.35)',
            0.6,
            'rgba(249, 115, 22, 0.65)',
            1,
            'rgba(251, 191, 36, 0.9)',
          ],
        },
      })

      map.addLayer({
        id: POIS_CIRCLE_ID,
        type: 'circle',
        source: POIS_SOURCE_ID,
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 10, 4, 15, 7],
          'circle-color': [
            'match',
            ['get', 'bucket'],
            'competitors',
            '#f43f5e',
            'demand_anchors',
            '#10b981',
            'complementary',
            '#22d3ee',
            '#94a3b8',
          ],
          'circle-stroke-width': 1.5,
          'circle-stroke-color': '#020617',
          'circle-opacity': 0.92,
        },
      })

      // Evidence highlighting GeoJSON sources & layers above POIs
      map.addSource(EVIDENCE_CATCHMENT_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addLayer({
        id: EVIDENCE_CATCHMENT_LINE_ID,
        type: 'line',
        source: EVIDENCE_CATCHMENT_SOURCE_ID,
        paint: {
          'line-color': '#fbbf24',
          'line-width': 3,
          'line-opacity': 0.9,
        },
      })

      map.addSource(EVIDENCE_QUADRANT_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addLayer({
        id: EVIDENCE_QUADRANT_FILL_ID,
        type: 'fill',
        source: EVIDENCE_QUADRANT_SOURCE_ID,
        paint: {
          'fill-color': '#f59e0b',
          'fill-opacity': 0.16,
        },
      })
      map.addLayer({
        id: EVIDENCE_QUADRANT_LINE_ID,
        type: 'line',
        source: EVIDENCE_QUADRANT_SOURCE_ID,
        paint: {
          'line-color': '#fbbf24',
          'line-width': 2.25,
          'line-dasharray': [3, 2],
        },
      })

      map.addSource(EVIDENCE_LINES_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addLayer({
        id: EVIDENCE_LINES_LAYER_ID,
        type: 'line',
        source: EVIDENCE_LINES_SOURCE_ID,
        paint: {
          'line-color': '#fbbf24',
          'line-width': 2.5,
          'line-dasharray': [2, 2],
          'line-opacity': 0.92,
        },
      })

      map.addSource(EVIDENCE_PIN_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addLayer({
        id: EVIDENCE_PIN_RING_ID,
        type: 'circle',
        source: EVIDENCE_PIN_SOURCE_ID,
        paint: {
          'circle-radius': 17,
          'circle-color': 'rgba(251, 191, 36, 0.16)',
          'circle-stroke-width': 3,
          'circle-stroke-color': '#fbbf24',
        },
      })

      map.addSource(EVIDENCE_POIS_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addLayer({
        id: EVIDENCE_POIS_HALO_ID,
        type: 'circle',
        source: EVIDENCE_POIS_SOURCE_ID,
        paint: {
          'circle-radius': 14,
          'circle-color': 'rgba(245, 158, 11, 0.28)',
          'circle-stroke-width': 1.5,
          'circle-stroke-color': '#fbbf24',
        },
      })
      map.addLayer({
        id: EVIDENCE_POIS_DOT_ID,
        type: 'circle',
        source: EVIDENCE_POIS_SOURCE_ID,
        paint: {
          'circle-radius': 7,
          'circle-color': '#fbbf24',
          'circle-stroke-width': 2,
          'circle-stroke-color': '#020617',
        },
      })
      map.addLayer({
        id: EVIDENCE_POIS_LABEL_ID,
        type: 'symbol',
        source: EVIDENCE_POIS_SOURCE_ID,
        layout: {
          'text-field': ['get', 'label'],
          'text-size': 11,
          'text-offset': [0, -1.65],
          'text-anchor': 'bottom',
          'text-allow-overlap': true,
        },
        paint: {
          'text-color': '#fef3c7',
          'text-halo-color': '#020617',
          'text-halo-width': 1.5,
        },
      })

      // Phase 5 H3 hexagonal choropleth GeoJSON layers
      map.addSource(H3_HEX_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addSource(H3_CENTROIDS_SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })

      map.addLayer({
        id: H3_HEX_FILL_ID,
        type: 'fill',
        source: H3_HEX_SOURCE_ID,
        layout: { visibility: 'none' },
        paint: {
          'fill-color': [
            'interpolate',
            ['linear'],
            ['get', 'viability_score'],
            25,
            '#1e293b',
            45,
            '#0e7490',
            60,
            '#10b981',
            75,
            '#f59e0b',
          ],
          'fill-opacity': [
            'case',
            ['==', ['get', 'budget_fit'], 'over_budget'],
            0.25,
            ['boolean', ['get', 'is_top_10'], false],
            0.72,
            0.45,
          ],
        },
      })

      map.addLayer({
        id: H3_HEX_OUTLINE_ID,
        type: 'line',
        source: H3_HEX_SOURCE_ID,
        layout: { visibility: 'none' },
        paint: {
          'line-color': '#334155',
          'line-width': 0.9,
          'line-opacity': 0.8,
        },
      })

      map.addLayer({
        id: H3_HEX_TOP10_OUTLINE_ID,
        type: 'line',
        source: H3_HEX_SOURCE_ID,
        filter: ['==', ['get', 'is_top_10'], true],
        layout: { visibility: 'none' },
        paint: {
          'line-color': '#34d399',
          'line-width': 2.2,
          'line-opacity': 0.95,
        },
      })

      map.addLayer({
        id: H3_HEX_SELECTED_OUTLINE_ID,
        type: 'line',
        source: H3_HEX_SOURCE_ID,
        filter: ['==', ['get', 'hex_id'], ''],
        layout: { visibility: 'none' },
        paint: {
          'line-color': '#fbbf24',
          'line-width': 3.2,
          'line-opacity': 1,
        },
      })

      map.addLayer({
        id: H3_RANK_LABELS_ID,
        type: 'symbol',
        source: H3_CENTROIDS_SOURCE_ID,
        layout: {
          visibility: 'none',
          'text-field': ['get', 'rankLabel'],
          'text-size': 12,
          'text-allow-overlap': true,
        },
        paint: {
          'text-color': '#fef3c7',
          'text-halo-color': '#020617',
          'text-halo-width': 1.75,
        },
      })

      map.on('mousemove', H3_HEX_FILL_ID, (event) => {
        if (workspaceModeRef.current !== 'discover') return
        const feature = event.features?.[0]
        if (!feature) return
        map.getCanvas().style.cursor = 'pointer'
        if (!hexHoverPopupRef.current) {
          hexHoverPopupRef.current = new mapboxgl.Popup({
            closeButton: false,
            closeOnClick: false,
            offset: 12,
            maxWidth: '270px',
            className: 'locentis-mapbox-popup',
          })
        }
        hexHoverPopupRef.current
          .setLngLat(event.lngLat)
          .setDOMContent(createHexHoverPopupContent(feature.properties || {}))
          .addTo(map)
      })

      map.on('mouseleave', H3_HEX_FILL_ID, () => {
        map.getCanvas().style.cursor = ''
        if (hexHoverPopupRef.current) {
          hexHoverPopupRef.current.remove()
        }
      })

      map.on('click', H3_HEX_FILL_ID, (event) => {
        if (workspaceModeRef.current !== 'discover') return
        const feature = event.features?.[0]
        const clickedId = feature?.properties?.hex_id
        if (clickedId) {
          onSelectHexRef.current?.(clickedId)
        }
      })

      map.on('mouseenter', POIS_CIRCLE_ID, () => {
        map.getCanvas().style.cursor = 'pointer'
      })

      map.on('mouseleave', POIS_CIRCLE_ID, () => {
        map.getCanvas().style.cursor = ''
      })

      map.on('click', POIS_CIRCLE_ID, (event) => {
        if (workspaceModeRef.current === 'discover') return
        const feature = event.features?.[0]
        if (!feature) return

        if (poiPopupRef.current) {
          poiPopupRef.current.remove()
        }

        const coords = feature.geometry?.coordinates
        if (!Array.isArray(coords) || coords.length < 2) return

        poiPopupRef.current = new mapboxgl.Popup({
          offset: 12,
          maxWidth: '260px',
          className: 'locentis-mapbox-popup',
        })
          .setLngLat(coords)
          .setDOMContent(createPoiPopupContent(feature.properties || {}))
          .addTo(map)
      })

      map.on('click', (event) => {
        if (workspaceModeRef.current === 'discover') return
        if (event.originalEvent?.target?.closest?.('.mapboxgl-marker')) {
          return
        }
        const hitPois = map.getLayer(POIS_CIRCLE_ID)
          ? map.queryRenderedFeatures(event.point, { layers: [POIS_CIRCLE_ID] })
          : []
        if (hitPois.length > 0) return

        onScanLocationRef.current?.({
          lat: Number(event.lngLat.lat.toFixed(6)),
          lng: Number(event.lngLat.lng.toFixed(6)),
        })
      })

      syncGeoJsonLayers(map, latestLayerStateRef.current)
      syncEvidenceGeoJsonLayers(map, latestLayerStateRef.current)
      syncH3ChoroplethLayers(map, latestLayerStateRef.current)
    })

    const resizeObserver = new ResizeObserver(() => {
      map.resize()
    })
    resizeObserver.observe(container)

    return () => {
      styleLoadedRef.current = false
      resizeObserver.disconnect()
      if (poiPopupRef.current) {
        poiPopupRef.current.remove()
        poiPopupRef.current = null
      }
      if (hexHoverPopupRef.current) {
        hexHoverPopupRef.current.remove()
        hexHoverPopupRef.current = null
      }
      if (targetMarkerRef.current) {
        targetMarkerRef.current.remove()
        targetMarkerRef.current = null
      }
      for (const entry of hotspotEntriesRef.current) {
        entry.popup.remove()
        entry.marker.remove()
      }
      hotspotEntriesRef.current = []
      map.remove()
      mapRef.current = null
    }
  }, [])

  // Sync target pin marker, GeoJSON catchment ring, POI dots, and heatmap layers.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    if (targetMarkerRef.current) {
      targetMarkerRef.current.remove()
      targetMarkerRef.current = null
    }

    if (targetCoords && workspaceMode !== 'discover') {
      targetMarkerRef.current = new mapboxgl.Marker({
        element: createTargetPinElement(),
        anchor: 'center',
      })
        .setLngLat([targetCoords.lng, targetCoords.lat])
        .addTo(map)
    }

    if (styleLoadedRef.current) {
      syncGeoJsonLayers(map, {
        targetCoords,
        scanRadius,
        serviceMode,
        travelTimeMin,
        siteAnalysis,
        layerToggles,
      })
      syncEvidenceGeoJsonLayers(
        map,
        {
          activeEvidence,
          targetCoords,
          scanRadius,
          serviceMode,
          travelTimeMin,
          siteAnalysis,
        },
        { fitCamera: Boolean(activeEvidence) },
      )
      syncH3ChoroplethLayers(map, {
        workspaceMode,
        hexGridData,
        selectedHexId,
        layerToggles,
      })
    }

    if (workspaceMode === 'discover' && poiPopupRef.current) {
      poiPopupRef.current.remove()
      poiPopupRef.current = null
    }
    if (workspaceMode !== 'discover' && hexHoverPopupRef.current) {
      hexHoverPopupRef.current.remove()
      hexHoverPopupRef.current = null
    }
  }, [
    targetCoords,
    scanRadius,
    serviceMode,
    travelTimeMin,
    siteAnalysis,
    activeEvidence,
    layerToggles,
    workspaceMode,
    hexGridData,
    selectedHexId,
  ])

  // Frame city overview camera when switching into Discovery mode or changing city.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    if (workspaceMode === 'discover') {
      const vp =
        DISCOVERY_CITY_VIEWPORTS[discoveryCity] || DISCOVERY_CITY_VIEWPORTS.lucknow
      map.flyTo({
        center: vp.center,
        zoom: vp.zoom,
        speed: 1.35,
        essential: true,
      })
    }
  }, [workspaceMode, discoveryCity])

  // Ease camera to selected hexagon in Discovery mode.
  useEffect(() => {
    const map = mapRef.current
    if (!map || workspaceMode !== 'discover' || !selectedHexId) return
    const match = (hexGridData?.features || []).find(
      (f) => f?.properties?.hex_id === selectedHexId,
    )
    const props = match?.properties
    if (props?.center_lng != null && props?.center_lat != null) {
      map.easeTo({
        center: [Number(props.center_lng), Number(props.center_lat)],
        zoom: Math.max(map.getZoom(), 12.6),
        duration: 500,
      })
    }
  }, [workspaceMode, selectedHexId, hexGridData])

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

    if (workspaceMode === 'discover') {
      return undefined
    }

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
  }, [cityData, workspaceMode])

  // Fly to focused hotspot and open its popup when changed from charts or map bar.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !cityData || workspaceMode === 'discover') return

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
  }, [focusedHotspot, cityData, workspaceMode])

  const selectedHexProps =
    workspaceMode === 'discover' && selectedHexId
      ? (hexGridData?.features || []).find(
          (f) => f?.properties?.hex_id === selectedHexId,
        )?.properties || null
      : null

  const displayCoords = targetCoords
    ? `${targetCoords.lat.toFixed(4)}°, ${targetCoords.lng.toFixed(4)}°`
    : cityData?.coordinates
      ? `${cityData.coordinates[1].toFixed(4)}°, ${cityData.coordinates[0].toFixed(4)}°`
      : null

  return (
    <section
      aria-label="Interactive map workspace"
      className="relative flex min-h-[500px] flex-col overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/60 shadow-xl shadow-black/30 lg:sticky lg:top-[8.25rem] lg:h-[calc(100vh-9.75rem)]"
    >
      {/* Mapbox mount node */}
      <div
        ref={mapContainerRef}
        className="absolute inset-0 h-full w-full"
        aria-label="Mapbox interactive city map"
      />

      {/* Top overlays */}
      {workspaceMode === 'discover' ? (
        <div className="pointer-events-none relative z-10 p-3.5 pr-14">
          <DiscoveryMapStatusBar
            discoveryCity={discoveryCity}
            discoveryCategory={discoveryCategory}
            hexGridData={hexGridData}
            isDiscovering={isDiscovering}
          />
        </div>
      ) : (
        <div className="pointer-events-none relative z-10 space-y-2 p-3.5 pr-14">
          <div className="flex flex-wrap items-center gap-2">
            <ScanStatusPill
              isSearching={isSearching}
              isAnalyzingSite={isAnalyzingSite}
              siteAnalysis={siteAnalysis}
              siteAnalysisError={siteAnalysisError}
              hasMapbox
            />

            {cityData ? (
              <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-slate-950/85 px-3 py-1.5 text-xs font-medium text-emerald-300 shadow-lg backdrop-blur-md">
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>
                  {cityData.name}, {cityData.country}
                </span>
                {cityData.isEstimated && (
                  <span className="ml-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-300">
                    Estimated
                  </span>
                )}
              </div>
            ) : (
              <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-950/80 px-3 py-1.5 text-xs text-slate-300 backdrop-blur-md">
                <Navigation className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
                <span>Click anywhere inside India to scan live OSM POIs</span>
              </div>
            )}

            {displayCoords && (
              <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-teal-500/30 bg-slate-950/85 px-3 py-1.5 font-mono text-[11px] text-teal-300 shadow-lg backdrop-blur-md">
                <Globe2
                  className="h-3.5 w-3.5 shrink-0 text-teal-400"
                  aria-hidden="true"
                />
                <span>{displayCoords}</span>
              </div>
            )}
          </div>

          <SpatialControlBar
            scanCategory={scanCategory}
            onScanCategoryChange={onScanCategoryChange}
            serviceMode={serviceMode}
            onServiceModeChange={onServiceModeChange}
            scanRadius={scanRadius}
            onScanRadiusChange={onScanRadiusChange}
            travelTimeMin={travelTimeMin}
            onTravelTimeChange={onTravelTimeChange}
            layerToggles={layerToggles}
            onToggleLayer={onToggleLayer}
          />
        </div>
      )}

      {/* Bottom overlays */}
      {workspaceMode === 'discover' ? (
        <div className="pointer-events-none relative z-10 mt-auto space-y-2.5 p-3.5 sm:p-4">
          {selectedHexProps && (
            <SelectedHexActionPill
              hexProps={selectedHexProps}
              isShortlisted={shortlistedHexIds.has(selectedHexProps.hex_id)}
              isShortlisting={shortlistingHexId === selectedHexProps.hex_id}
              onShortlist={() => onShortlistHex?.(selectedHexProps)}
              onInspect={() => onInspectHex?.(selectedHexProps)}
              onClear={() => onSelectHex?.(null)}
            />
          )}
          <div className="flex flex-wrap items-end justify-between gap-2">
            <H3ScoreLegend hexGridData={hexGridData} />
            <OsmAttributionLink />
          </div>
        </div>
      ) : (
        <div className="pointer-events-none relative z-10 mt-auto space-y-2.5 p-3.5 sm:p-4">
          {activeEvidence && (
            <ActiveEvidenceCallout
              activeEvidence={activeEvidence}
              onClear={onClearEvidence}
            />
          )}

          {cityData?.hotspots?.length > 0 && (
            <div className="pointer-events-auto rounded-xl border border-slate-800/90 bg-slate-950/90 p-2.5 shadow-2xl backdrop-blur-md">
              <div className="mb-2 flex items-center justify-between gap-2 px-1">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                  <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                  {cityData.hotspots.length} Commercial Hotspots
                </span>
                <span className="text-[11px] text-slate-400">
                  Click a hotspot to fly &amp; scan
                </span>
              </div>

              <div className="flex flex-wrap gap-1.5 pb-0.5">
                {cityData.hotspots.map((hotspot) => {
                  const isActive = focusedHotspot?.name === hotspot.name
                  return (
                    <button
                      key={hotspot.name}
                      type="button"
                      onClick={() => onSelectHotspot?.(hotspot)}
                      aria-pressed={isActive}
                      className={`flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1 text-left text-xs transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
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
          )}

          <div className="flex justify-end">
            <OsmAttributionLink />
          </div>
        </div>
      )}
    </section>
  )
}

function ActiveEvidenceCallout({ activeEvidence, onClear }) {
  const docs = activeEvidence.documents || []
  const facts = activeEvidence.facts || []
  const sourceRefs = Array.from(
    new Set(facts.map((f) => f.source_ref).filter(Boolean)),
  ).slice(0, 3)

  return (
    <div
      role="status"
      aria-label="Active map evidence callout"
      className="pointer-events-auto rounded-xl border border-amber-500/45 bg-slate-950/92 p-3 shadow-2xl shadow-black/60 backdrop-blur-md"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-amber-300">
            <Sparkles className="h-3 w-3" aria-hidden="true" />
            Active Map Evidence
          </span>

          {(activeEvidence.factIds || []).map((fid) => (
            <span
              key={fid}
              className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] font-medium text-teal-300"
            >
              {fid}
            </span>
          ))}
        </div>

        <button
          type="button"
          onClick={() => onClear?.()}
          aria-label="Clear active map evidence"
          className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-lg border border-slate-800 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300 transition hover:border-amber-500/40 hover:text-amber-200"
        >
          <X className="h-3 w-3" aria-hidden="true" />
          <span>Clear</span>
        </button>
      </div>

      <p className="mt-1.5 text-xs leading-relaxed text-slate-100">
        {activeEvidence.text}
      </p>

      {docs.length > 0 && (
        <div className="mt-2 rounded-lg border border-amber-500/25 bg-amber-950/20 px-2.5 py-1.5 text-[11px] text-amber-100">
          <div className="flex items-center gap-1.5 font-medium text-amber-300">
            <FileText className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>{docs[0].authority}</span>
          </div>
          {docs[0].key_rules?.[0] && (
            <p className="mt-0.5 text-[10.5px] text-amber-100/85">
              {docs[0].key_rules[0]}
            </p>
          )}
        </div>
      )}

      {sourceRefs.length > 0 && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
          <span>Sources:</span>
          {sourceRefs.map((ref) => (
            <span
              key={ref}
              className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-slate-300"
            >
              {ref}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

function MapPlaceholderFallback({
  cityData,
  isSearching,
  focusedHotspot,
  onSelectHotspot,
  scanCategory,
  onScanCategoryChange,
  serviceMode,
  onServiceModeChange,
  scanRadius,
  onScanRadiusChange,
  travelTimeMin,
  onTravelTimeChange,
  layerToggles,
  onToggleLayer,
  targetCoords,
  siteAnalysis,
  activeEvidence,
  onClearEvidence,
  isAnalyzingSite,
  siteAnalysisError,
}) {
  const displayCoords = targetCoords
    ? `${targetCoords.lat.toFixed(4)}°, ${targetCoords.lng.toFixed(4)}°`
    : cityData?.coordinates
      ? `${cityData.coordinates[1].toFixed(4)}°, ${cityData.coordinates[0].toFixed(4)}°`
      : null

  return (
    <section
      aria-label="Interactive map workspace"
      className="relative flex min-h-[480px] flex-col justify-between overflow-hidden rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4 shadow-xl shadow-black/30 sm:p-5 lg:sticky lg:top-[8.25rem] lg:h-[calc(100vh-9.75rem)]"
    >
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

      {/* Top status & Spatial Scan Control Bar */}
      <div className="relative z-10 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <ScanStatusPill
            isSearching={isSearching}
            isAnalyzingSite={isAnalyzingSite}
            siteAnalysis={siteAnalysis}
            siteAnalysisError={siteAnalysisError}
            hasMapbox={false}
          />

          {cityData && (
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300 backdrop-blur-sm">
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>
                  {cityData.name}, {cityData.country}
                </span>
              </div>

              {displayCoords && (
                <div className="inline-flex items-center gap-1.5 rounded-full border border-teal-500/30 bg-slate-950/85 px-3 py-1.5 font-mono text-[11px] text-teal-300 backdrop-blur-sm">
                  <Globe2
                    className="h-3.5 w-3.5 shrink-0 text-teal-400"
                    aria-hidden="true"
                  />
                  <span>{displayCoords}</span>
                </div>
              )}
            </div>
          )}
        </div>

        <SpatialControlBar
          scanCategory={scanCategory}
          onScanCategoryChange={onScanCategoryChange}
          serviceMode={serviceMode}
          onServiceModeChange={onServiceModeChange}
          scanRadius={scanRadius}
          onScanRadiusChange={onScanRadiusChange}
          travelTimeMin={travelTimeMin}
          onTravelTimeChange={onTravelTimeChange}
          layerToggles={layerToggles}
          onToggleLayer={onToggleLayer}
        />
      </div>

      {/* Centered token setup / active hotspot card */}
      <div className="relative z-10 my-auto flex items-center justify-center py-6">
        <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-950/90 p-6 text-center shadow-2xl shadow-black/50 backdrop-blur-md">
          <div className="mx-auto mb-3.5 flex h-12 w-12 items-center justify-center rounded-2xl border border-emerald-500/30 bg-gradient-to-br from-emerald-500/20 to-teal-500/10 text-emerald-400">
            <MapIcon className="h-6 w-6" aria-hidden="true" />
          </div>

          <h2 className="text-base font-semibold tracking-tight text-slate-100 sm:text-lg">
            Interactive Map Canvas — Ready for Mapbox
          </h2>

          <div className="mt-3.5 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-left">
            <div className="flex items-start gap-2.5">
              <KeyRound
                className="mt-0.5 h-4 w-4 shrink-0 text-amber-300"
                aria-hidden="true"
              />
              <div className="text-xs leading-relaxed text-slate-300">
                <p className="font-medium text-amber-200">
                  Add a Mapbox token for click-anywhere map rendering
                </p>
                <p className="mt-1 text-slate-400">
                  Add{' '}
                  <code className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[11px] text-emerald-300">
                    VITE_MAPBOX_TOKEN=your_token
                  </code>{' '}
                  to <code className="font-mono text-slate-200">.env</code> and
                  restart Vite. Spatial scans still run automatically via city
                  and hotspot selection.
                </p>
              </div>
            </div>
          </div>

          {cityData && (
            <div className="mt-4 flex flex-wrap items-center justify-center gap-1.5">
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
          )}

          <div className="mt-4 flex items-center justify-center gap-4 border-t border-slate-800/80 pt-3.5 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
              Spatial Layers Ready
            </span>
            <span aria-hidden="true" className="text-slate-700">
              •
            </span>
            <span>India Backend Connected</span>
          </div>
        </div>
      </div>

      {/* Bottom coordinate footer */}
      <div className="relative z-10 space-y-2">
        {activeEvidence && (
          <ActiveEvidenceCallout
            activeEvidence={activeEvidence}
            onClear={onClearEvidence}
          />
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <span>Locentis Spatial Engine • FastAPI + OSM</span>
          <div className="flex items-center gap-2">
            <OsmAttributionLink />
            <span className="font-mono text-[11px] text-slate-500">
              {cityData
                ? serviceMode === 'delivery'
                  ? `DELIVERY: ${cityData.name.toUpperCase()} • ${travelTimeMin} MIN`
                  : `QUERY: ${cityData.name.toUpperCase()} • ${scanRadius}M`
                : 'NO CITY SELECTED'}
            </span>
          </div>
        </div>
      </div>
    </section>
  )
}

function SpatialControlBar({
  scanCategory,
  onScanCategoryChange,
  serviceMode,
  onServiceModeChange,
  scanRadius,
  onScanRadiusChange,
  travelTimeMin,
  onTravelTimeChange,
  layerToggles,
  onToggleLayer,
}) {
  return (
    <div className="pointer-events-auto flex flex-wrap items-center gap-2 rounded-xl border border-slate-800/90 bg-slate-950/90 p-2 shadow-xl backdrop-blur-md">
      {/* Category Selector */}
      <div className="flex items-center gap-1.5">
        <Crosshair
          className="h-3.5 w-3.5 shrink-0 text-emerald-400"
          aria-hidden="true"
        />
        <select
          value={scanCategory}
          onChange={(event) => onScanCategoryChange?.(event.target.value)}
          aria-label="Business category for spatial scan"
          className="cursor-pointer rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs font-medium text-slate-100 focus:border-emerald-500/60 focus:outline-none"
        >
          {BUSINESS_CATEGORIES.map((cat) => (
            <option key={cat.id} value={cat.id}>
              {cat.label}
            </option>
          ))}
        </select>
      </div>

      {/* Walk-In vs Delivery Segmented Toggle */}
      <div
        role="group"
        aria-label="Service catchment mode"
        className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900/75 p-0.5"
      >
        {SERVICE_MODES.map((mode) => {
          const active = serviceMode === mode.id
          return (
            <button
              key={mode.id}
              type="button"
              onClick={() => onServiceModeChange?.(mode.id)}
              aria-pressed={active}
              className={`cursor-pointer rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
                active
                  ? mode.id === 'delivery'
                    ? 'bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40'
                    : 'bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {mode.label}
            </button>
          )
        })}
      </div>

      {/* Walk-In Radius Pills or Delivery Isochrone Minutes Pills */}
      {serviceMode === 'delivery' ? (
        <div
          role="group"
          aria-label="Delivery travel time isochrone"
          className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900/75 p-0.5"
        >
          {TRAVEL_TIME_OPTIONS.map((opt) => {
            const active = travelTimeMin === opt.value
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => onTravelTimeChange?.(opt.value)}
                aria-pressed={active}
                className={`cursor-pointer rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
                  active
                    ? 'bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {opt.label}
              </button>
            )
          })}
        </div>
      ) : (
        <div
          role="group"
          aria-label="Catchment radius"
          className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900/75 p-0.5"
        >
          {RADIUS_OPTIONS.map((opt) => {
            const active = scanRadius === opt.value
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => onScanRadiusChange?.(opt.value)}
                aria-pressed={active}
                className={`cursor-pointer rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
                  active
                    ? 'bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {opt.label}
              </button>
            )
          })}
        </div>
      )}

      {/* Map Layer Toggles */}
      <div
        role="group"
        aria-label="Map layer toggles"
        className="flex flex-wrap items-center gap-1"
      >
        {LAYER_CONTROLS.map(({ key, label, dotCls }) => {
          const enabled = layerToggles[key]
          return (
            <button
              key={key}
              type="button"
              onClick={() => onToggleLayer(key)}
              aria-pressed={enabled}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                enabled
                  ? 'border-slate-700 bg-slate-900 text-slate-200'
                  : 'border-slate-800/70 bg-slate-950/60 text-slate-500 line-through'
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  enabled ? dotCls : 'bg-slate-600'
                }`}
              />
              <span>{label}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

function OsmAttributionLink() {
  return (
    <a
      href="https://www.openstreetmap.org/copyright"
      target="_blank"
      rel="noopener noreferrer"
      className="pointer-events-auto inline-flex items-center rounded-md border border-slate-800/90 bg-slate-950/85 px-2 py-0.5 text-[10px] font-medium text-slate-400 shadow-sm backdrop-blur-sm transition hover:border-emerald-500/40 hover:text-emerald-300"
    >
      © OpenStreetMap contributors
    </a>
  )
}

function DiscoveryMapStatusBar({
  discoveryCity,
  discoveryCategory,
  hexGridData,
  isDiscovering,
}) {
  const cityLabel =
    DISCOVERY_CITY_VIEWPORTS[discoveryCity]?.label || discoveryCity
  const catLabel =
    BUSINESS_CATEGORIES.find((c) => c.id === discoveryCategory)?.label ||
    discoveryCategory

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-emerald-500/40 bg-slate-950/90 px-3 py-1.5 text-xs font-medium text-emerald-300 shadow-lg backdrop-blur-md">
        {isDiscovering ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        ) : (
          <Hexagon className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
        )}
        <span>
          {isDiscovering
            ? 'Loading H3 Choropleth...'
            : `H3 Res-8 Grid • ${hexGridData?.total_hexes ?? 0} Hexes`}
        </span>
      </div>

      <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-slate-700/80 bg-slate-950/85 px-3 py-1.5 text-xs font-medium text-slate-200 shadow-lg backdrop-blur-md">
        <MapPin className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
        <span>
          {cityLabel} • {catLabel}
        </span>
      </div>

      {hexGridData && (
        <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-cyan-500/35 bg-slate-950/85 px-3 py-1.5 text-[11px] font-medium text-cyan-300 shadow-lg backdrop-blur-md">
          <span>
            {hexGridData.service_mode === 'delivery'
              ? 'Delivery Isochrone Mode'
              : 'Walk-In Street Radius Mode'}
          </span>
        </div>
      )}
    </div>
  )
}

function SelectedHexActionPill({
  hexProps,
  isShortlisted,
  isShortlisting,
  onShortlist,
  onInspect,
  onClear,
}) {
  const fitLabel =
    DISCOVERY_BUDGET_LABELS[hexProps.budget_fit] || String(hexProps.budget_fit || '')
  return (
    <div
      role="region"
      aria-label="Selected hexagon quick actions"
      className="pointer-events-auto flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-amber-500/45 bg-slate-950/92 p-3 shadow-2xl shadow-black/60 backdrop-blur-md"
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="rounded bg-amber-500/20 px-1.5 py-0.5 font-mono text-[10px] font-bold text-amber-300">
            {hexProps.is_top_10 ? `#${hexProps.rank}` : 'H3 Hex'}
          </span>
          <h4 className="truncate text-xs font-semibold text-slate-100">
            {hexProps.locality_label}
          </h4>
          <span className="rounded border border-emerald-500/35 bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-emerald-300">
            LVI {Number(hexProps.viability_score || 0).toFixed(1)} ({hexProps.grade})
          </span>
        </div>
        <p className="mt-1 text-[11px] text-slate-300">
          Est. ₹{Math.round(Number(hexProps.effective_monthly_rent_inr || 0)).toLocaleString('en-IN')}/mo •{' '}
          {Number(hexProps.population_density_per_sqkm || 0).toLocaleString('en-IN')}/km² •{' '}
          <span className="text-slate-400">{fitLabel}</span>
        </p>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          disabled={isShortlisting}
          onClick={onShortlist}
          className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
            isShortlisted
              ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-200'
              : 'border-emerald-500/50 bg-emerald-500 text-slate-950 hover:bg-emerald-400'
          }`}
        >
          {isShortlisting ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          ) : isShortlisted ? (
            <BookmarkCheck className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <BookmarkPlus className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span>{isShortlisted ? 'Shortlisted ✓' : 'Shortlist'}</span>
        </button>

        <button
          type="button"
          onClick={onInspect}
          className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40 hover:text-cyan-200"
        >
          <Crosshair className="h-3.5 w-3.5 text-cyan-400" aria-hidden="true" />
          <span>Inspect Pin</span>
        </button>

        <button
          type="button"
          onClick={onClear}
          aria-label="Clear selected hex"
          className="cursor-pointer rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-400 hover:text-slate-200"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>
  )
}

function H3ScoreLegend({ hexGridData }) {
  return (
    <div className="pointer-events-auto inline-flex max-w-full flex-wrap items-center gap-2.5 rounded-xl border border-slate-800/90 bg-slate-950/90 px-3 py-2 text-[11px] text-slate-300 shadow-2xl backdrop-blur-md">
      <span className="font-semibold uppercase tracking-wider text-slate-400">
        H3 Viability Legend
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="h-2.5 w-2.5 rounded-sm bg-[#1e293b] ring-1 ring-slate-600" />
        <span>Low (&lt;45)</span>
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="h-2.5 w-2.5 rounded-sm bg-[#0e7490]" />
        <span>Moderate (45–59)</span>
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="h-2.5 w-2.5 rounded-sm bg-[#10b981]" />
        <span>Strong (60–74)</span>
      </span>
      <span className="inline-flex items-center gap-1">
        <span className="h-2.5 w-2.5 rounded-sm bg-[#f59e0b]" />
        <span>Prime (75+)</span>
      </span>
      <span className="inline-flex items-center gap-1 border-l border-slate-800 pl-2">
        <span className="h-2.5 w-2.5 rounded-sm border-2 border-[#34d399]" />
        <span>Top-10 Highlight</span>
      </span>
      {hexGridData && (
        <span className="font-mono text-[10px] text-slate-400">
          Range: {Number(hexGridData.score_min || 0).toFixed(1)}–
          {Number(hexGridData.score_max || 0).toFixed(1)}
        </span>
      )}
    </div>
  )
}

function ScanStatusPill({
  isSearching,
  isAnalyzingSite,
  siteAnalysis,
  siteAnalysisError,
  hasMapbox,
}) {
  if (isSearching || isAnalyzingSite) {
    return (
      <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-emerald-500/35 bg-slate-950/85 px-3 py-1.5 text-xs font-medium text-emerald-300 shadow-lg backdrop-blur-md">
        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        <span>{isAnalyzingSite ? 'Scanning OSM...' : 'Geocoding city...'}</span>
      </div>
    )
  }

  if (siteAnalysisError?.code === 'BACKEND_OFFLINE') {
    return (
      <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-rose-500/40 bg-slate-950/90 px-3 py-1.5 text-xs font-medium text-rose-300 shadow-lg backdrop-blur-md">
        <span className="h-2 w-2 rounded-full bg-rose-400" />
        <span>API Offline — Start FastAPI on :8000</span>
      </div>
    )
  }

  if (siteAnalysisError) {
    return (
      <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-amber-500/40 bg-slate-950/90 px-3 py-1.5 text-xs font-medium text-amber-300 shadow-lg backdrop-blur-md">
        <span className="h-2 w-2 rounded-full bg-amber-400" />
        <span>Scan Warning</span>
      </div>
    )
  }

  if (siteAnalysis) {
    const isPostgis = siteAnalysis.data_source === 'postgis-geofabrik'
    const isCacheHit = siteAnalysis.cache_hit
    const dotCls = isPostgis
      ? 'bg-emerald-400'
      : isCacheHit
        ? 'bg-cyan-400'
        : 'bg-emerald-400'
    const label = isPostgis
      ? 'PostGIS • Geofabrik'
      : isCacheHit
        ? 'SQLite Cache Hit'
        : 'Live OSM'
    const borderCls = isPostgis
      ? 'border-emerald-500/40 bg-slate-950/90 text-emerald-300'
      : 'border-slate-700/80 bg-slate-950/85 text-slate-200'

    return (
      <div
        className={`pointer-events-auto inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium shadow-lg backdrop-blur-md ${borderCls}`}
      >
        <span className={`h-2 w-2 rounded-full ${dotCls}`} />
        <span>{label}</span>
      </div>
    )
  }

  return (
    <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-950/85 px-3 py-1.5 text-xs font-medium text-slate-300 shadow-lg backdrop-blur-md">
      <span
        className={`h-2 w-2 rounded-full ${
          hasMapbox ? 'bg-emerald-400' : 'bg-amber-400'
        }`}
      />
      <span>{hasMapbox ? 'Mapbox Dark • Live' : 'Mapbox Token Optional'}</span>
    </div>
  )
}
