import { CITIES_DATA } from '../data/citiesData.js'

const COMPETITION_LEVELS = ['Low-Moderate', 'Moderate', 'Moderate-High', 'High']
const STARTUP_DENSITIES = ['Emerging', 'Growing', 'High']
const CATEGORY_TEMPLATES = [
  'Cafes & F&B',
  'Retail',
  'Tech & Coworking',
  'Health & Wellness',
  'Quick Commerce',
]
const TREND_MONTHS = ['Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function findCuratedCity(cityName) {
  if (typeof cityName !== 'string') return null

  const normalized = cityName.trim().replace(/\s+/g, ' ')
  if (!normalized) return null

  const lower = normalized.toLowerCase()
  const slug = lower.replace(/\s+/g, '-')

  return (
    CITIES_DATA.find(
      (city) => city.name.toLowerCase() === lower || city.id === slug,
    ) || null
  )
}

/**
 * Returns the 6 curated Indian business hub names for quick selection in the UI.
 *
 * @returns {string[]}
 */
export function getSuggestedCities() {
  return CITIES_DATA.map((city) => city.name)
}

/**
 * Checks whether the given city name matches one of the curated Indian hubs.
 *
 * @param {string} cityName
 * @returns {boolean}
 */
export function isCuratedCity(cityName) {
  return Boolean(findCuratedCity(cityName))
}

/**
 * Looks up a curated Indian city profile (case-insensitive) or deterministically
 * generates a realistic estimated Indian city intelligence object when outside the
 * curated dataset. Coordinates and currency stay strictly scoped to India (₹).
 *
 * @param {string} cityName - User-entered or quick-picked Indian city name.
 * @param {{ name?: string, country?: string, coordinates?: [number, number] } | null} [geocodedData=null]
 * @returns {object | null} Structured Indian city intelligence profile or null for blank input.
 */
export function analyzeCityData(cityName, geocodedData = null) {
  if (typeof cityName !== 'string') return null

  const normalized = cityName.trim().replace(/\s+/g, ' ')
  if (!normalized) return null

  const curatedMatch = findCuratedCity(normalized)
  if (curatedMatch) {
    return {
      ...curatedMatch,
      isEstimated: false,
    }
  }

  return buildEstimatedCityProfile(normalized, geocodedData)
}

function formatDisplayCityName(rawName) {
  return rawName
    .split(' ')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join(' ')
}

function hashCitySeed(value) {
  let hash = 2166136261
  for (let i = 0; i < value.length; i += 1) {
    hash ^= value.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return hash >>> 0
}

function seededUnit(seed, offset) {
  const mixed = Math.imul(seed ^ (offset * 0x9e3779b1), 0x85ebca6b) >>> 0
  return (mixed % 10000) / 10000
}

function buildEstimatedCityProfile(rawName, geocodedData) {
  const hasGeocodedCoords =
    Array.isArray(geocodedData?.coordinates) &&
    geocodedData.coordinates.length >= 2 &&
    Number.isFinite(geocodedData.coordinates[0]) &&
    Number.isFinite(geocodedData.coordinates[1])

  const displayName = geocodedData?.name || formatDisplayCityName(rawName)
  const seed = hashCitySeed(displayName.toLowerCase())

  const opportunityScore = 66 + (seed % 23)
  const footTrafficIndex = 65 + ((seed >>> 3) % 25)
  const growthPct = (9.2 + seededUnit(seed, 1) * 9.3).toFixed(1)
  const rentInr = 55 + ((seed >>> 5) % 81)

  // Constrain deterministic fallback coordinates strictly within mainland India.
  const lng = hasGeocodedCoords
    ? Number(geocodedData.coordinates[0].toFixed(4))
    : Number((73 + seededUnit(seed, 3) * 14).toFixed(4))
  const lat = hasGeocodedCoords
    ? Number(geocodedData.coordinates[1].toFixed(4))
    : Number((11 + seededUnit(seed, 2) * 18).toFixed(4))

  const competitionLevel = COMPETITION_LEVELS[(seed >>> 7) % COMPETITION_LEVELS.length]
  const startupDensity = STARTUP_DENSITIES[(seed >>> 9) % STARTUP_DENSITIES.length]

  const businessCategories = buildEstimatedCategories(seed)
  const monthlyTrend = buildEstimatedTrend(seed, opportunityScore)
  const hotspots = buildEstimatedHotspots(displayName, lng, lat, seed, opportunityScore)

  return {
    id: displayName.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
    name: displayName,
    country: 'India',
    coordinates: [lng, lat],
    zoom: 12,
    isEstimated: true,
    isGeocoded: hasGeocodedCoords,
    opportunityScore,
    summary: `Estimated Indian market baseline for ${displayName}: growing urban spending power and emerging high-street corridors signal viable entry points across F&B, retail, and convenience services.`,
    metrics: {
      marketGrowth: `+${growthPct}%`,
      footTrafficIndex,
      competitionLevel,
      avgCommercialRent: `₹${rentInr}/sq.ft/mo`,
      startupDensity,
    },
    businessCategories,
    monthlyTrend,
    hotspots,
    aiBaseline: {
      strengths: [
        `Rising digital UPI adoption and urban spending momentum across ${displayName}.`,
        `Moderate commercial lease rates (₹${rentInr}/sq.ft/mo) compared with India's tier-one metros.`,
        `Strong whitespace for modern omnichannel retail and specialty hospitality.`,
      ],
      risks: [
        `Estimated baseline pending local street-level footfall and catchment validation.`,
        `Micro-location visibility near primary transit and market junctions remains critical.`,
      ],
      recommendedBusinesses: [
        'Neighborhood Specialty Cafe & Bakery',
        'Omnichannel Wellness & Fitness Studio',
        'Express Urban Convenience & Fulfillment Hub',
      ],
    },
  }
}

function buildEstimatedCategories(seed) {
  const weights = CATEGORY_TEMPLATES.map(
    (_, index) => 12 + Math.floor(seededUnit(seed, 10 + index) * 18),
  )
  const totalWeight = weights.reduce((sum, w) => sum + w, 0)

  let runningSum = 0
  return CATEGORY_TEMPLATES.map((name, index) => {
    const share =
      index === CATEGORY_TEMPLATES.length - 1
        ? 100 - runningSum
        : Math.round((weights[index] / totalWeight) * 100)
    runningSum += share

    const growth = Number((8.4 + seededUnit(seed, 20 + index) * 15.2).toFixed(1))
    return { name, share, growth }
  })
}

function buildEstimatedTrend(seed, baseScore) {
  const baseDemand = Math.max(58, baseScore - 11)
  const baseBusinesses = 65 + (seed % 55)

  return TREND_MONTHS.map((month, index) => {
    const stepLift = index * 2
    const jitter = Math.round((seededUnit(seed, 30 + index) - 0.35) * 4)
    return {
      month,
      demandIndex: Math.min(98, baseDemand + stepLift + jitter),
      newBusinesses: baseBusinesses + index * 7 + Math.round(seededUnit(seed, 40 + index) * 8),
    }
  })
}

function buildEstimatedHotspots(cityName, baseLng, baseLat, seed, baseScore) {
  const zones = [
    { suffix: 'Central Business District', category: 'Cafes & F&B' },
    { suffix: 'Tech & Startup Corridor', category: 'Tech & Coworking' },
    { suffix: 'High Street Retail Quarter', category: 'Retail' },
    { suffix: 'Midtown Wellness Hub', category: 'Health & Wellness' },
    { suffix: 'Transit & Logistics Node', category: 'Quick Commerce' },
  ]

  return zones.map((zone, index) => {
    // Scatter deterministically within ~0.02-0.05 degrees around the city center.
    const angle = index * ((2 * Math.PI) / zones.length) + seededUnit(seed, 60 + index) * 0.55
    const radius = 0.02 + seededUnit(seed, 50 + index) * 0.03
    const lngOffset = radius * Math.cos(angle)
    const latOffset = radius * Math.sin(angle)

    const score = Math.min(96, Math.max(62, baseScore + 4 - index * 2 + ((seed >>> index) % 3)))

    return {
      name: `${cityName} ${zone.suffix}`,
      coordinates: [
        Number((baseLng + lngOffset).toFixed(4)),
        Number((baseLat + latOffset).toFixed(4)),
      ],
      category: zone.category,
      opportunityScore: score,
      highlight: `Projected ${zone.category.toLowerCase()} demand zone within ${cityName}, India.`,
    }
  })
}
