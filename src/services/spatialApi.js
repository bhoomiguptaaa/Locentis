/**
 * Locentis Frontend Spatial API Client
 *
 * Connects the React UI to the FastAPI geospatial backend via Vite's dev
 * proxy (/api -> http://127.0.0.1:8000) or VITE_API_BASE_URL in production.
 */

const API_BASE = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') || ''
const AUTH_TOKEN_STORAGE_KEY = 'locentis_auth_token'

export function getAuthToken() {
  try {
    return window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function setAuthToken(token) {
  try {
    if (token) {
      window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token)
    } else {
      window.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY)
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
}

export function clearAuthToken() {
  setAuthToken('')
}

export function authHeaders() {
  const token = getAuthToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export class SpatialApiError extends Error {
  /**
   * @param {string} message
   * @param {{ code?: string, status?: number, retryAfterSeconds?: number | null }} [meta]
   */
  constructor(
    message,
    { code = 'API_ERROR', status = 0, retryAfterSeconds = null } = {},
  ) {
    super(message)
    this.name = 'SpatialApiError'
    this.code = code
    this.status = status
    this.retryAfterSeconds = retryAfterSeconds
  }
}

function extractFastApiErrorMessage(detail, fallbackMessage) {
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim()
  }

  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    if (typeof detail.message === 'string' && detail.message.trim()) {
      return detail.message.trim()
    }
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0]
    if (typeof first?.msg === 'string' && first.msg.trim()) {
      return first.msg.replace(/^Value error,\s*/i, '').trim()
    }
  }

  return fallbackMessage
}

function classifyErrorCode(status, message, detail) {
  if (status === 401) {
    return 'UNAUTHORIZED'
  }
  if (status === 429) {
    return 'RATE_LIMITED'
  }
  if (status === 422) {
    return /india|geofence/i.test(message) ? 'GEOFENCE_ERROR' : 'VALIDATION_ERROR'
  }
  if (status === 503 || detail?.error === 'overpass_unavailable') {
    return 'OVERPASS_TIMEOUT'
  }
  if (status === 404 || detail?.error === 'scan_not_cached') {
    return 'NOT_CACHED'
  }
  return 'API_ERROR'
}

function parseRetryAfter(response, message) {
  const headerVal = Number.parseInt(response.headers.get('Retry-After') || '', 10)
  if (Number.isFinite(headerVal) && headerVal > 0) {
    return headerVal
  }
  const match = String(message || '').match(/(\d+)\s*seconds?/i)
  if (match) {
    const parsed = Number.parseInt(match[1], 10)
    if (Number.isFinite(parsed) && parsed > 0) return parsed
  }
  return 60
}

async function requestJson(path, { method = 'GET', body, signal } = {}) {
  const url = `${API_BASE}${path}`
  const headers = {
    ...authHeaders(),
    ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
  }

  let response
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') {
      throw error
    }
    throw new SpatialApiError(
      'FastAPI spatial backend is offline or unreachable on :8000.',
      { code: 'BACKEND_OFFLINE', status: 0 },
    )
  }

  let data = null
  try {
    data = await response.json()
  } catch {
    data = null
  }

  if (!response.ok) {
    // Vite's HTTP proxy returns 502/504 with empty/non-JSON body when :8000 is down.
    if (response.status >= 502 && data === null) {
      throw new SpatialApiError(
        'FastAPI spatial backend is offline or unreachable on :8000.',
        { code: 'BACKEND_OFFLINE', status: response.status },
      )
    }

    const fallback =
      response.status === 429
        ? 'AI comparison rate limit reached. Please wait before retrying.'
        : response.status === 503
          ? 'OpenStreetMap Overpass mirrors timed out. Please retry shortly.'
          : `Spatial API request failed (${response.status}).`

    const message = extractFastApiErrorMessage(data?.detail, fallback)
    const code = classifyErrorCode(response.status, message, data?.detail)
    const retryAfterSeconds =
      response.status === 429 ? parseRetryAfter(response, message) : null
    throw new SpatialApiError(message, {
      code,
      status: response.status,
      retryAfterSeconds,
    })
  }

  return data
}

function parseContentDispositionFilename(headerVal, fallback) {
  if (!headerVal) return fallback
  const match = String(headerVal).match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i)
  if (match && match[1]) {
    return match[1].trim()
  }
  return fallback
}

async function requestBlobDownload(
  path,
  { method = 'POST', body, fallbackFilename = 'locentis_report.pdf', signal } = {},
) {
  const url = `${API_BASE}${path}`
  const headers = {
    ...authHeaders(),
    ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
  }

  let response
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new SpatialApiError(
      'FastAPI spatial backend is offline or unreachable on :8000.',
      { code: 'BACKEND_OFFLINE', status: 0 },
    )
  }

  if (!response.ok) {
    let data = null
    try {
      data = await response.json()
    } catch {
      data = null
    }
    const message = extractFastApiErrorMessage(
      data?.detail,
      `PDF export failed (${response.status}).`,
    )
    throw new SpatialApiError(message, {
      code: classifyErrorCode(response.status, message, data?.detail),
      status: response.status,
    })
  }

  const blob = await response.blob()
  const filename = parseContentDispositionFilename(
    response.headers.get('Content-Disposition'),
    fallbackFilename,
  )

  const objectUrl = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => window.URL.revokeObjectURL(objectUrl), 1000)

  return { filename }
}

/**
 * Checks whether the FastAPI backend is reachable and healthy.
 *
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<{ status: string, service: string, region: string, version: string }>}
 */
export function checkBackendHealth({ signal } = {}) {
  return requestJson('/api/health', { signal })
}

/**
 * Scans live OpenStreetMap POIs and computes the Locentis Viability Index.
 *
 * @param {object} payload
 * @param {number} payload.lat
 * @param {number} payload.lng
 * @param {number} payload.radius_m
 * @param {string} payload.business_category
 * @param {string | null} [payload.city_name]
 * @param {object | null} [payload.weights]
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<object>}
 */
export function analyzeSite(
  {
    lat,
    lng,
    radius_m,
    business_category,
    city_name = null,
    weights = null,
    service_mode = 'walk_in',
    travel_time_min = 15,
    user_rent_inr_sqft = null,
  },
  { signal } = {},
) {
  const body = {
    lat,
    lng,
    radius_m,
    business_category,
    city_name: city_name || null,
    service_mode,
    travel_time_min,
  }
  if (weights) {
    body.weights = weights
  }
  if (user_rent_inr_sqft !== null && user_rent_inr_sqft !== undefined) {
    body.user_rent_inr_sqft = user_rent_inr_sqft
  }

  return requestJson('/api/v1/spatial/analyze', {
    method: 'POST',
    body,
    signal,
  })
}

/**
 * Recomputes Locentis Viability Index instantaneously using client-supplied POIs
 * or cached spatial data without re-querying Overpass.
 *
 * @param {object} payload
 * @param {number} payload.lat
 * @param {number} payload.lng
 * @param {number} payload.radius_m
 * @param {string} payload.business_category
 * @param {string | null} [payload.city_name]
 * @param {object} payload.weights
 * @param {object | null} [payload.pois]
 * @param {'walk_in' | 'delivery'} [payload.service_mode='walk_in']
 * @param {number} [payload.travel_time_min=15]
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<object>}
 */
export function rescoreSite(
  {
    lat,
    lng,
    radius_m,
    business_category,
    city_name = null,
    weights,
    pois = null,
    service_mode = 'walk_in',
    travel_time_min = 15,
    user_rent_inr_sqft = null,
  },
  { signal } = {},
) {
  const body = {
    lat,
    lng,
    radius_m,
    business_category,
    city_name: city_name || null,
    weights,
    service_mode,
    travel_time_min,
  }
  if (pois) {
    body.pois = pois
  }
  if (user_rent_inr_sqft !== null && user_rent_inr_sqft !== undefined) {
    body.user_rent_inr_sqft = user_rent_inr_sqft
  }

  return requestJson('/api/v1/spatial/rescore', {
    method: 'POST',
    body,
    signal,
  })
}

/**
 * Simulates INR store unit economics, break-even daily orders, 3-scenario stress tests,
 * and a 12-month Base cumulative cash-flow curve grounded in site LVI metrics.
 *
 * @param {object} payload
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<object>}
 */
export function simulateUnitEconomics(payload, { signal } = {}) {
  return requestJson('/api/v1/economics/simulate', {
    method: 'POST',
    body: payload,
    signal,
  })
}

/**
 * Fetches all saved candidate sites scoped to the active tenant and optional project.
 */
export function fetchShortlist({ projectId = null, signal } = {}) {
  const qs = projectId
    ? `?project_id=${encodeURIComponent(projectId)}`
    : ''
  return requestJson(`/api/v1/shortlist${qs}`, { signal })
}

/**
 * Saves a scanned Indian site (and optional unit economics) to shortlist.
 */
export function saveSiteToShortlist(
  {
    label,
    notes = '',
    project_id = null,
    projectId = null,
    site_analysis,
    unit_economics = null,
  },
  { signal } = {},
) {
  const resolvedProjectId = project_id || projectId || null
  const body = { label, notes, site_analysis }
  if (resolvedProjectId) {
    body.project_id = resolvedProjectId
  }
  if (unit_economics) {
    body.unit_economics = unit_economics
  }
  return requestJson('/api/v1/shortlist', {
    method: 'POST',
    body,
    signal,
  })
}

/**
 * Deletes a saved shortlisted site by UUID.
 */
export function deleteShortlistSite(siteId, { signal } = {}) {
  return requestJson(`/api/v1/shortlist/${encodeURIComponent(siteId)}`, {
    method: 'DELETE',
    signal,
  })
}

export const deleteShortlistedSite = deleteShortlistSite

/**
 * Compares 2 to 3 shortlisted sites with deterministic winners and AI verdict.
 */
export function compareShortlistedSites(siteIds, { signal } = {}) {
  return requestJson('/api/v1/shortlist/compare', {
    method: 'POST',
    body: { site_ids: siteIds },
    signal,
  })
}

/**
 * Fetches category scoring profiles (weights, decay curves, agglomeration rules).
 */
export function fetchCategoryProfiles({ signal } = {}) {
  return requestJson('/api/v1/spatial/category-profiles', { signal })
}

/**
 * Fetches the cached leave-one-out validation benchmark report for the pilot dataset.
 */
export function fetchValidationReport(
  { bootstraps = 500, includeRows = false } = {},
  { signal } = {},
) {
  const params = new URLSearchParams({
    bootstraps: String(bootstraps),
    include_rows: String(Boolean(includeRows)),
  })
  return requestJson(`/api/v1/validation/report?${params.toString()}`, { signal })
}

/**
 * Runs the leave-one-out validation benchmark on user-supplied CSV text.
 */
export function evaluateValidationCsv(
  { csvContent, bootstraps = 500, includeRows = false },
  { signal } = {},
) {
  return requestJson('/api/v1/validation/evaluate-csv', {
    method: 'POST',
    body: {
      csv_content: csvContent,
      bootstraps,
      include_rows: Boolean(includeRows),
    },
    signal,
  })
}

/**
 * Returns the backend URL for downloading the validation CSV template.
 */
export function getValidationTemplateUrl() {
  return `${API_BASE}/api/v1/validation/template-csv`
}

/**
 * Fetches the cached 30-question Geo-Semantic Grounding & Hallucination Eval report.
 */
export function fetchGeoEvalReport({ signal } = {}) {
  return requestJson('/api/v1/geo/eval-report', { signal })
}

/**
 * Searches and ranks Top-K H3 micro-markets under city, category, and INR budget caps.
 */
export function searchDiscoveryAreas(
  {
    citySlug,
    businessCategory,
    serviceMode = null,
    maxMonthlyRentInr = null,
    maxSetupCapexInr = null,
    areaSqft = null,
    minViabilityScore = null,
    topK = 10,
    includeOverBudgetFallback = true,
  },
  { signal } = {},
) {
  const body = {
    city_slug: citySlug,
    business_category: businessCategory,
    top_k: topK,
    include_over_budget_fallback: Boolean(includeOverBudgetFallback),
  }
  if (serviceMode) body.service_mode = serviceMode
  if (maxMonthlyRentInr != null && Number(maxMonthlyRentInr) > 0) {
    body.max_monthly_rent_inr = Number(maxMonthlyRentInr)
  }
  if (maxSetupCapexInr != null && Number(maxSetupCapexInr) > 0) {
    body.max_setup_capex_inr = Number(maxSetupCapexInr)
  }
  if (areaSqft != null && Number(areaSqft) >= 100) {
    body.area_sqft = Math.round(Number(areaSqft))
  }
  if (minViabilityScore != null && Number(minViabilityScore) >= 0) {
    body.min_viability_score = Number(minViabilityScore)
  }

  return requestJson('/api/v1/discovery/search', {
    method: 'POST',
    body,
    signal,
  })
}

/**
 * Fetches the full GeoJSON FeatureCollection of precomputed H3 hexagons for Mapbox choropleth rendering.
 */
export function fetchDiscoveryHexGrid(
  {
    citySlug,
    businessCategory,
    serviceMode = null,
    maxMonthlyRentInr = null,
    maxSetupCapexInr = null,
    areaSqft = null,
  },
  { signal } = {},
) {
  const params = new URLSearchParams({
    city_slug: citySlug,
    business_category: businessCategory,
  })
  if (serviceMode) params.set('service_mode', serviceMode)
  if (maxMonthlyRentInr != null && Number(maxMonthlyRentInr) > 0) {
    params.set('max_monthly_rent_inr', String(Number(maxMonthlyRentInr)))
  }
  if (maxSetupCapexInr != null && Number(maxSetupCapexInr) > 0) {
    params.set('max_setup_capex_inr', String(Number(maxSetupCapexInr)))
  }
  if (areaSqft != null && Number(areaSqft) >= 100) {
    params.set('area_sqft', String(Math.round(Number(areaSqft))))
  }
  return requestJson(`/api/v1/discovery/hex-grid?${params.toString()}`, { signal })
}

/**
 * Directly shortlists a discovered H3 hex with zero map pin drops or Overpass calls.
 */
export function shortlistDiscoveredHex(
  {
    hexId,
    citySlug,
    businessCategory,
    serviceMode = null,
    label = null,
    notes = '',
    projectId = null,
    areaSqft = null,
    userRentInrSqft = null,
  },
  { signal } = {},
) {
  const body = {
    hex_id: hexId,
    city_slug: citySlug,
    business_category: businessCategory,
    notes: notes || '',
  }
  if (serviceMode) body.service_mode = serviceMode
  if (label && label.trim()) body.label = label.trim()
  if (projectId) body.project_id = projectId
  if (areaSqft != null && Number(areaSqft) >= 100) {
    body.area_sqft = Math.round(Number(areaSqft))
  }
  if (userRentInrSqft != null && Number(userRentInrSqft) > 0) {
    body.user_rent_inr_sqft = Number(userRentInrSqft)
  }

  return requestJson('/api/v1/discovery/shortlist-hex', {
    method: 'POST',
    body,
    signal,
  })
}

/**
 * Fetches H3 discovery grid coverage readiness across pilot cities.
 */
export function fetchDiscoveryCoverage({ signal } = {}) {
  return requestJson('/api/v1/discovery/coverage', { signal })
}

/**
 * Registers a new user account and returns Bearer JWT + UserPublic + Default Workspace.
 */
export function registerUser({ name, email, password }, { signal } = {}) {
  return requestJson('/api/v1/auth/register', {
    method: 'POST',
    body: { name, email, password },
    signal,
  })
}

/**
 * Authenticates an existing user and returns Bearer JWT + UserPublic.
 */
export function loginUser({ email, password }, { signal } = {}) {
  return requestJson('/api/v1/auth/login', {
    method: 'POST',
    body: { email, password },
    signal,
  })
}

/**
 * Fetches the currently authenticated user profile from the active JWT.
 */
export function fetchCurrentUser({ signal } = {}) {
  return requestJson('/api/v1/auth/me', { signal })
}

/**
 * Lists all saved expansion projects belonging to the authenticated user.
 */
export function fetchProjects({ signal } = {}) {
  return requestJson('/api/v1/projects', { signal })
}

/**
 * Creates a new expansion project workspace for the authenticated user.
 */
export function createProject(
  {
    name,
    description = '',
    citySlug = null,
    defaultCategory = null,
    targetMonthlyRentInr = null,
  },
  { signal } = {},
) {
  const body = { name, description }
  if (citySlug) body.city_slug = citySlug
  if (defaultCategory) body.default_category = defaultCategory
  if (targetMonthlyRentInr != null && Number(targetMonthlyRentInr) > 0) {
    body.target_monthly_rent_inr = Number(targetMonthlyRentInr)
  }
  return requestJson('/api/v1/projects', {
    method: 'POST',
    body,
    signal,
  })
}

/**
 * Partially updates an expansion project owned by the authenticated user.
 */
export function updateProject(projectId, payload, { signal } = {}) {
  return requestJson(`/api/v1/projects/${encodeURIComponent(projectId)}`, {
    method: 'PATCH',
    body: payload,
    signal,
  })
}

/**
 * Deletes an expansion project owned by the authenticated user.
 */
export function deleteProject(projectId, { signal } = {}) {
  return requestJson(`/api/v1/projects/${encodeURIComponent(projectId)}`, {
    method: 'DELETE',
    signal,
  })
}

/**
 * Downloads a server-generated ReportLab executive PDF brief for a single scanned site.
 */
export function downloadSitePdfReport(
  {
    siteAnalysis,
    economics = null,
    memo = null,
    label = null,
    projectName = null,
  },
  { signal } = {},
) {
  const body = { site_analysis: siteAnalysis }
  if (economics) body.economics = economics
  if (memo) body.memo = memo
  if (label) body.label = label
  if (projectName) body.project_name = projectName

  return requestBlobDownload('/api/v1/reports/site-pdf', {
    method: 'POST',
    body,
    fallbackFilename: 'locentis_site_brief.pdf',
    signal,
  })
}

/**
 * Downloads a server-generated executive shortlist PDF for a saved project or tenant shortlist.
 */
export function downloadProjectPdfReport(
  { projectId = null, siteIds = null, title = null } = {},
  { signal } = {},
) {
  const body = {}
  if (projectId) body.project_id = projectId
  if (Array.isArray(siteIds) && siteIds.length > 0) body.site_ids = siteIds
  if (title && title.trim()) body.title = title.trim()

  return requestBlobDownload('/api/v1/reports/project-pdf', {
    method: 'POST',
    body,
    fallbackFilename: 'locentis_project_report.pdf',
    signal,
  })
}
