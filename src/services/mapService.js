/**
 * Locentis Map Service Layer (India-Focused)
 *
 * Manages Mapbox GL JS token access and forward city geocoding restricted
 * strictly to Indian cities via the Mapbox Geocoding v5 API.
 */

const PLACEHOLDER_TOKENS = new Set([
  'your_mapbox_access_token_here',
  'your_token',
])

/**
 * Returns the configured Mapbox public access token from Vite environment
 * variables, or an empty string when missing or still set to a placeholder.
 *
 * @returns {string}
 */
export function getMapboxToken() {
  const rawToken = import.meta.env.VITE_MAPBOX_TOKEN
  if (typeof rawToken !== 'string') return ''

  const trimmed = rawToken.trim()
  if (!trimmed || PLACEHOLDER_TOKENS.has(trimmed)) return ''
  return trimmed
}

/**
 * Indicates whether a usable Mapbox access token is configured.
 *
 * @returns {boolean}
 */
export function hasMapboxToken() {
  return Boolean(getMapboxToken())
}

/**
 * Geocodes an Indian city name using the Mapbox Places Geocoding API (&country=IN).
 * Returns { notFoundInIndia: true } when a token is active and Mapbox finds zero
 * Indian matches, or null when no token is configured or a network error occurs.
 *
 * @param {string} cityName - Target Indian city name to geocode.
 * @param {object} [options]
 * @param {AbortSignal} [options.signal] - Optional abort signal for stale requests.
 * @returns {Promise<
 *   | { name: string, country: string, coordinates: [number, number] }
 *   | { notFoundInIndia: true }
 *   | null
 * >}
 */
export async function geocodeCity(cityName, { signal } = {}) {
  const token = getMapboxToken()
  if (!token || typeof cityName !== 'string') return null

  const trimmed = cityName.trim().replace(/\s+/g, ' ')
  if (!trimmed) return null

  const endpoint = `https://api.mapbox.com/geocoding/v5/mapbox.places/${encodeURIComponent(
    trimmed,
  )}.json?types=place&country=IN&limit=1&access_token=${encodeURIComponent(token)}`

  try {
    const response = await fetch(endpoint, { signal })
    if (!response.ok) return null

    const data = await response.json()
    const features = Array.isArray(data?.features) ? data.features : []
    if (features.length === 0) {
      return { notFoundInIndia: true }
    }

    const feature = features[0]
    if (!Array.isArray(feature.center) || feature.center.length < 2) {
      return { notFoundInIndia: true }
    }

    const placeParts =
      typeof feature.place_name === 'string'
        ? feature.place_name
            .split(',')
            .map((part) => part.trim())
            .filter(Boolean)
        : []

    const name = feature.text || placeParts[0] || trimmed

    return {
      name,
      country: 'India',
      coordinates: [Number(feature.center[0]), Number(feature.center[1])],
    }
  } catch {
    return null
  }
}
