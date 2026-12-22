/**
 * Locentis Frontend AI Analyst Client
 *
 * Consumes FastAPI AI endpoints (/api/v1/ai/*) grounded in live OpenStreetMap
 * POIs and LVI scores, with a graceful offline fallback when the backend is down.
 */

const API_BASE = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') || ''

export class AiRateLimitError extends Error {
  /**
   * @param {string} message
   * @param {number} [retryAfterSeconds=60]
   */
  constructor(message, retryAfterSeconds = 60) {
    super(message)
    this.name = 'AiRateLimitError'
    this.status = 429
    this.retryAfterSeconds = retryAfterSeconds
  }
}

function parseRetryAfterSeconds(response, detailMessage) {
  const headerVal = Number.parseInt(response.headers.get('Retry-After') || '', 10)
  if (Number.isFinite(headerVal) && headerVal > 0) {
    return headerVal
  }
  const match = String(detailMessage || '').match(/(\d+)\s*seconds?/i)
  if (match) {
    const parsed = Number.parseInt(match[1], 10)
    if (Number.isFinite(parsed) && parsed > 0) return parsed
  }
  return 60
}

async function throwIfRateLimited(response) {
  if (response.status !== 429) return

  let payload = null
  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  const detail =
    typeof payload?.detail === 'string' && payload.detail.trim()
      ? payload.detail.trim()
      : payload?.detail?.message || ''
  const retryAfterSeconds = parseRetryAfterSeconds(response, detail)
  const message =
    detail || `Rate limit reached — retry in ${retryAfterSeconds}s.`
  throw new AiRateLimitError(message, retryAfterSeconds)
}

const CATEGORY_LABELS = {
  cafe_fnb: 'Cafes & F&B',
  retail: 'Retail',
  tech_coworking: 'Tech & Coworking',
  health_wellness: 'Health & Wellness',
  quick_commerce: 'Quick Commerce',
}

/**
 * Queries backend Gemini configuration status without exposing credentials.
 *
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<{ configured: boolean, model: string }>}
 */
export async function fetchAiStatus({ signal } = {}) {
  try {
    const response = await fetch(`${API_BASE}/api/v1/ai/status`, { signal })
    if (!response.ok) {
      return { configured: false, model: 'deterministic-spatial-v1' }
    }
    return await response.json()
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    return { configured: false, model: 'offline-fallback' }
  }
}

/**
 * Generates an investment-grade site memo grounded in the scanned siteAnalysis object.
 *
 * @param {object} siteAnalysis - Full payload from /api/v1/spatial/analyze or /rescore.
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<object | null>}
 */
export async function generateInvestmentMemo(siteAnalysis, { signal } = {}) {
  if (!siteAnalysis) return null

  try {
    const response = await fetch(`${API_BASE}/api/v1/ai/investment-memo`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ site_analysis: siteAnalysis }),
      signal,
    })

    await throwIfRateLimited(response)

    if (response.ok) {
      return await response.json()
    }
  } catch (error) {
    if (error?.name === 'AbortError') return null
    if (error instanceof AiRateLimitError || error?.status === 429) {
      throw error
    }
  }

  if (signal?.aborted) return null
  return buildOfflineMemo(siteAnalysis)
}

/**
 * Sends a grounded site-selection question to the Locentis Spatial Analyst.
 *
 * @param {object} siteAnalysis
 * @param {string} question
 * @param {Array<{ role: 'user' | 'assistant', content: string }>} [history=[]]
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<{ reply: string, citations: string[], source: string, model: string } | null>}
 */
export async function chatWithSpatialAnalyst(
  siteAnalysis,
  question,
  history = [],
  { signal } = {},
) {
  const trimmed = typeof question === 'string' ? question.trim() : ''
  if (!siteAnalysis || !trimmed) return null

  try {
    const response = await fetch(`${API_BASE}/api/v1/ai/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        site_analysis: siteAnalysis,
        question: trimmed,
        history: history.slice(-6).map((msg) => ({
          role: msg.role,
          content: msg.content,
        })),
      }),
      signal,
    })

    await throwIfRateLimited(response)

    if (response.ok) {
      return await response.json()
    }
  } catch (error) {
    if (error?.name === 'AbortError') return null
    if (error instanceof AiRateLimitError || error?.status === 429) {
      throw error
    }
  }

  if (signal?.aborted) return null
  return buildOfflineChatReply(siteAnalysis, trimmed)
}

function buildOfflineMemo(site) {
  const { scoring, counts, pois, location, radius_m: radiusM } = site
  const sub = scoring.factor_breakdown.sub_scores
  const rent = scoring.estimated_rent_inr_sqft
  const bestQ = scoring.recommended_micro_direction
  const bestMetrics = scoring.quadrants[bestQ]
  const catLabel = CATEGORY_LABELS[site.business_category] || site.business_category
  const cityLabel = location.city_name || 'this Indian site'

  const nearestAnchor = pois?.demand_anchors?.[0]
  const nearestComp = pois?.competitors?.[0]
  const nearestSyn = pois?.complementary?.[0]

  const anchorNote = nearestAnchor
    ? `anchored by ${nearestAnchor.name} (${Math.round(nearestAnchor.distance_m)}m)`
    : `across ${counts.demand_anchors} nearby demand anchors`

  return {
    executive_verdict: `${cityLabel} pin scores ${scoring.viability_score}/100 (Grade ${scoring.grade}) for ${catLabel} within ${radiusM}m, ${anchorNote}. Estimated commercial rent averages ₹${rent.mid}/sq.ft/mo (₹${rent.min}–₹${rent.max}).`,
    micro_location_thesis: `Within ${radiusM}m of (${location.lat.toFixed(4)}°, ${location.lng.toFixed(4)}°), Demand Pull is ${sub.demand_pull}/100 while ${nearestComp ? `${nearestComp.name} sits ${Math.round(nearestComp.distance_m)}m away` : `${counts.competitors} competitors operate locally`}. The ${bestQ} quadrant leads at ${bestMetrics.net_opportunity_index}/100 net opportunity.`,
    strengths: [
      nearestAnchor
        ? `${nearestAnchor.name} (${Math.round(nearestAnchor.distance_m)}m) supports walk-in footfall.`
        : `Accessibility index of ${sub.accessibility}/100.`,
      `${bestQ} quadrant offers ${bestMetrics.demand_anchors} anchors vs. ${bestMetrics.competitors} competitors.`,
      nearestSyn
        ? `Cross-visitation potential near ${nearestSyn.name} (${Math.round(nearestSyn.distance_m)}m).`
        : `${counts.complementary} complementary venues in catchment.`,
    ],
    risks: [
      nearestComp
        ? `Nearest rival ${nearestComp.name} at ${Math.round(nearestComp.distance_m)}m.`
        : 'Limited competitor benchmark validation.',
      `Benchmark rent of ₹${rent.min}–₹${rent.max}/sq.ft/mo (${rent.city_tier}) requires strong conversion.`,
    ],
    mitigation_strategies: [
      `Orient storefront signage toward the ${bestQ} approach.`,
      `Keep lease commitments near or below ₹${rent.mid}/sq.ft/mo.`,
      'Pair walk-in traffic with UPI loyalty and hyperlocal delivery.',
    ],
    recommended_concepts: [
      {
        title: `${catLabel} Express Flagship`,
        target_audience: 'Daily commuters & nearby office/residential catchments',
        positioning_why: `Captures ${bestQ} quadrant demand at ₹${rent.mid}/sq.ft/mo.`,
      },
      {
        title: 'Compact Omnichannel Storefront',
        target_audience: 'Walk-in and quick-delivery neighborhood buyers',
        positioning_why: `Balances rent against ${sub.demand_pull}/100 Demand Pull.`,
      },
    ],
    launch_roadmap_90d: [
      {
        phase: 'Days 1–30: Site Audit',
        focus: 'Footfall & lease verification',
        actions: [
          `Audit peak traffic along ${bestQ} approaches.`,
          `Benchmark rent quotes against ₹${rent.mid}/sq.ft/mo.`,
        ],
      },
      {
        phase: 'Days 31–60: Fit-Out',
        focus: 'Licensing & buildout',
        actions: [
          'Complete store interiors, signage, and UPI checkout setup.',
          'Run hyperlocal pre-launch geo-targeted offers.',
        ],
      },
      {
        phase: 'Days 61–90: Launch & Scale',
        focus: 'Repeat conversion',
        actions: [
          'Optimize peak-hour staffing and ticket mix.',
          'Track 30-day repeat customer share.',
        ],
      },
    ],
    source: 'deterministic-analyst',
    model: 'client-offline-fallback',
  }
}

function buildOfflineChatReply(site, question) {
  const q = question.toLowerCase()
  const { scoring, counts, pois } = site
  const sub = scoring.factor_breakdown.sub_scores
  const rent = scoring.estimated_rent_inr_sqft
  const bestQ = scoring.recommended_micro_direction
  const bestQMetrics = scoring.quadrants[bestQ]
  const nearestComp = pois?.competitors?.[0]
  const nearestAnchor = pois?.demand_anchors?.[0]

  if (/compet|rival|threat|cannibal/.test(q) && nearestComp) {
    return {
      reply: `Nearest rival ${nearestComp.name} sits ${Math.round(nearestComp.distance_m)}m away (${counts.competitors} competitors total), yielding ${sub.competitive_headroom}/100 headroom.`,
      citations: [`${nearestComp.name} (${Math.round(nearestComp.distance_m)}m)`],
      source: 'deterministic-analyst',
      model: 'client-offline-fallback',
    }
  }

  if (/quadrant|direction|strongest|compass/.test(q)) {
    return {
      reply: `${bestQ} leads at ${bestQMetrics.net_opportunity_index}/100 (${bestQMetrics.demand_anchors} anchors vs. ${bestQMetrics.competitors} competitors).`,
      citations: [`${bestQ} Quadrant (${bestQMetrics.net_opportunity_index}/100)`],
      source: 'deterministic-analyst',
      model: 'client-offline-fallback',
    }
  }

  return {
    reply: `LVI is ${scoring.viability_score}/100 (Grade ${scoring.grade}) with ${counts.demand_anchors} anchors${nearestAnchor ? ` led by ${nearestAnchor.name} (${Math.round(nearestAnchor.distance_m)}m)` : ''} and estimated rent ₹${rent.mid}/sq.ft/mo.`,
    citations: [`LVI ${scoring.viability_score}/100`, `Rent ₹${rent.mid}/sq.ft/mo`],
    source: 'deterministic-analyst',
    model: 'client-offline-fallback',
  }
}
