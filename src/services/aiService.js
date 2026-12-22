/**
 * Locentis AI Service Layer (India Market Edition)
 *
 * Connects to the Google Gemini REST API when VITE_AI_API_KEY is configured and
 * seamlessly falls back to a deterministic, data-grounded Smart Analytics Engine
 * tailored for Indian urban markets and INR (₹) lease economics.
 */

const GEMINI_MODEL = 'gemini-2.5-flash'
const GEMINI_ENDPOINT = `https://generativelanguage.googleapis.com/v1beta/models/${GEMINI_MODEL}:generateContent`
const REQUEST_TIMEOUT_MS = 12000

const PLACEHOLDER_KEYS = new Set([
  'your_ai_api_key_here',
  'your_api_key',
  'your_gemini_api_key_here',
])

const SECTOR_CATEGORY_MAP = {
  'Cafes & F&B': 'Cafes & F&B',
  Retail: 'Retail',
  'Tech & SaaS': 'Tech & Coworking',
  'Health & Wellness': 'Health & Wellness',
}

function getAiApiKey() {
  const raw = import.meta.env.VITE_AI_API_KEY
  if (typeof raw !== 'string') return ''

  const trimmed = raw.trim()
  if (!trimmed || PLACEHOLDER_KEYS.has(trimmed)) return ''
  return trimmed
}

/**
 * Checks whether a usable AI API key is configured in VITE_AI_API_KEY.
 *
 * @returns {boolean}
 */
export function hasAiApiKey() {
  return Boolean(getAiApiKey())
}

/**
 * Generates a structured Indian business location brief tailored to a city,
 * business sector, and optional focused neighborhood hotspot.
 *
 * @param {object} cityData - Resolved Indian city intelligence profile.
 * @param {string} [businessType='All Sectors'] - Target sector filter.
 * @param {object | null} [focusedHotspot=null] - Selected neighborhood hotspot, if any.
 * @param {object} [options]
 * @param {AbortSignal} [options.signal] - Optional abort signal for stale requests.
 * @returns {Promise<{
 *   verdict: string,
 *   strengths: string[],
 *   risks: string[],
 *   recommendedVentures: Array<{ title: string, fitReason: string }>,
 *   actionPlan: string[],
 *   source: 'live-ai' | 'local-engine',
 * } | null>}
 */
export async function generateCityBrief(
  cityData,
  businessType = 'All Sectors',
  focusedHotspot = null,
  { signal } = {},
) {
  if (!cityData) return null

  const apiKey = getAiApiKey()
  if (apiKey) {
    const context = buildCityContextSummary(cityData, businessType, focusedHotspot)
    const prompt = [
      'You are Locentis, an executive Indian Business Location Intelligence Consultant.',
      'Ground all recommendations in Indian consumer demographics, high-street/metro dynamics, and INR (₹) commercial lease economics.',
      'Return strictly valid JSON with this exact shape:',
      '{',
      '  "verdict": "2-sentence executive summary grounded in the Indian city metrics and INR lease context",',
      '  "strengths": ["3 concise data-backed strengths"],',
      '  "risks": ["2-3 concise operational or Indian market risks"],',
      '  "recommendedVentures": [{"title": "Venture Name", "fitReason": "1 concise sentence"}],',
      '  "actionPlan": ["Step 1 ...", "Step 2 ...", "Step 3 ..."]',
      '}',
      'Keep recommendedVentures to 3 items and actionPlan to 3 items. Be crisp, practical, and cite real figures from the context below.',
      '',
      context,
    ].join('\n')

    const rawText = await callGemini(apiKey, {
      contents: [{ role: 'user', parts: [{ text: prompt }] }],
      generationConfig: {
        responseMimeType: 'application/json',
        temperature: 0.35,
      },
      signal,
    })

    if (signal?.aborted) return null

    const parsed = parseBriefJson(rawText)
    if (parsed) {
      return {
        ...parsed,
        source: 'live-ai',
      }
    }
  }

  if (signal?.aborted) return null
  return buildLocalBrief(cityData, businessType, focusedHotspot)
}

/**
 * Answers a business expansion question grounded in the active Indian city metrics,
 * INR pricing context, selected sector, focused hotspot, and recent chat history.
 *
 * @param {object} cityData - Resolved Indian city intelligence profile.
 * @param {string} question - User question for the Locentis Agent.
 * @param {object} [options]
 * @param {string} [options.businessType='All Sectors']
 * @param {object | null} [options.focusedHotspot=null]
 * @param {Array<{ role: 'user' | 'assistant', content: string }>} [options.history=[]]
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<{ reply: string, source: 'live-ai' | 'local-engine' } | null>}
 */
export async function askBusinessConsultant(
  cityData,
  question,
  {
    businessType = 'All Sectors',
    focusedHotspot = null,
    history = [],
    signal,
  } = {},
) {
  const trimmedQuestion = typeof question === 'string' ? question.trim() : ''
  if (!cityData || !trimmedQuestion) return null

  const apiKey = getAiApiKey()
  if (apiKey) {
    const context = buildCityContextSummary(cityData, businessType, focusedHotspot)
    const systemText = [
      'You are Locentis ("Your Business Consultant Agent"), a sharp Indian market location strategy advisor.',
      'Answer in 2 to 4 crisp sentences using the exact numbers, INR (₹) commercial rent figures, Indian neighborhoods, and categories provided.',
      'Never invent statistics outside the data below.',
      '',
      context,
    ].join('\n')

    const recentContents = history.slice(-6).map((item) => ({
      role: item.role === 'user' ? 'user' : 'model',
      parts: [{ text: item.content }],
    }))

    recentContents.push({
      role: 'user',
      parts: [{ text: trimmedQuestion }],
    })

    const reply = await callGemini(apiKey, {
      systemInstruction: { parts: [{ text: systemText }] },
      contents: recentContents,
      generationConfig: {
        temperature: 0.45,
        maxOutputTokens: 320,
      },
      signal,
    })

    if (signal?.aborted) return null

    if (reply) {
      return {
        reply,
        source: 'live-ai',
      }
    }
  }

  if (signal?.aborted) return null
  return {
    reply: buildLocalReply(cityData, trimmedQuestion, {
      businessType,
      focusedHotspot,
    }),
    source: 'local-engine',
  }
}

async function callGemini(
  apiKey,
  { contents, systemInstruction, generationConfig, signal },
) {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)

  const handleExternalAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) {
      clearTimeout(timeoutId)
      return ''
    }
    signal.addEventListener('abort', handleExternalAbort, { once: true })
  }

  try {
    const payload = {
      contents,
      generationConfig,
    }
    if (systemInstruction) {
      payload.systemInstruction = systemInstruction
    }

    const response = await fetch(
      `${GEMINI_ENDPOINT}?key=${encodeURIComponent(apiKey)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal,
      },
    )

    if (!response.ok) return ''

    const data = await response.json()
    const parts = data?.candidates?.[0]?.content?.parts
    if (!Array.isArray(parts)) return ''

    return parts
      .map((part) => (typeof part?.text === 'string' ? part.text : ''))
      .join('')
      .trim()
  } catch {
    return ''
  } finally {
    clearTimeout(timeoutId)
    if (signal) {
      signal.removeEventListener('abort', handleExternalAbort)
    }
  }
}

function parseBriefJson(rawText) {
  if (!rawText) return null

  const cleaned = rawText
    .replace(/^```json\s*/i, '')
    .replace(/^```\s*/i, '')
    .replace(/```\s*$/i, '')
    .trim()

  try {
    const parsed = JSON.parse(cleaned)
    if (!parsed || typeof parsed !== 'object') return null

    const verdict =
      typeof parsed.verdict === 'string' ? parsed.verdict.trim() : ''
    const strengths = sanitizeStringArray(parsed.strengths, 3)
    const risks = sanitizeStringArray(parsed.risks, 3)
    const actionPlan = sanitizeStringArray(parsed.actionPlan, 3)
    const recommendedVentures = Array.isArray(parsed.recommendedVentures)
      ? parsed.recommendedVentures
          .filter(
            (item) =>
              item &&
              typeof item.title === 'string' &&
              typeof item.fitReason === 'string',
          )
          .slice(0, 3)
          .map((item) => ({
            title: item.title.trim(),
            fitReason: item.fitReason.trim(),
          }))
      : []

    if (
      !verdict ||
      strengths.length === 0 ||
      risks.length === 0 ||
      recommendedVentures.length === 0 ||
      actionPlan.length === 0
    ) {
      return null
    }

    return {
      verdict,
      strengths,
      risks,
      recommendedVentures,
      actionPlan,
    }
  } catch {
    return null
  }
}

function sanitizeStringArray(items, limit) {
  if (!Array.isArray(items)) return []
  return items
    .filter((item) => typeof item === 'string' && item.trim())
    .slice(0, limit)
    .map((item) => item.trim())
}

function buildCityContextSummary(cityData, businessType, focusedHotspot) {
  const categorySummary = (cityData.businessCategories || [])
    .map((cat) => `${cat.name}: ${cat.share}% share (+${cat.growth}% YoY)`)
    .join('; ')

  const hotspotSummary = (cityData.hotspots || [])
    .map(
      (spot) =>
        `${spot.name} [${spot.category}, score ${spot.opportunityScore}/100] — ${spot.highlight}`,
    )
    .join('; ')

  const trend = cityData.monthlyTrend || []
  const trendSummary =
    trend.length > 0
      ? `${trend[0].month} demand ${trend[0].demandIndex} (${trend[0].newBusinesses} launches) -> ${trend[trend.length - 1].month} demand ${trend[trend.length - 1].demandIndex} (${trend[trend.length - 1].newBusinesses} launches)`
      : 'N/A'

  const lines = [
    `Indian City: ${cityData.name}, India${cityData.isEstimated ? ' (Estimated Baseline)' : ''}`,
    `Target Business Sector: ${businessType}`,
    `Focused Hotspot: ${focusedHotspot ? `${focusedHotspot.name} (${focusedHotspot.category}, score ${focusedHotspot.opportunityScore}/100 — ${focusedHotspot.highlight})` : 'None (City-wide)'}`,
    `Opportunity Score: ${cityData.opportunityScore}/100`,
    `Metrics (INR Currency): Market Growth ${cityData.metrics.marketGrowth}, Foot Traffic ${cityData.metrics.footTrafficIndex}/100, Competition ${cityData.metrics.competitionLevel}, Avg Commercial Rent ${cityData.metrics.avgCommercialRent}, Startup Density ${cityData.metrics.startupDensity}`,
    `Categories: ${categorySummary}`,
    `6-Month Trend: ${trendSummary}`,
    `Hotspots: ${hotspotSummary}`,
  ]

  if (cityData.aiBaseline) {
    lines.push(
      `Baseline Strengths: ${(cityData.aiBaseline.strengths || []).join(' | ')}`,
    )
    lines.push(
      `Baseline Risks: ${(cityData.aiBaseline.risks || []).join(' | ')}`,
    )
    lines.push(
      `Baseline Ventures: ${(cityData.aiBaseline.recommendedBusinesses || []).join(' | ')}`,
    )
  }

  return lines.join('\n')
}

function getMatchedCategory(cityData, businessType) {
  const categories = cityData.businessCategories || []
  if (businessType === 'All Sectors') {
    return [...categories].sort((a, b) => b.growth - a.growth)[0] || null
  }

  const targetName = SECTOR_CATEGORY_MAP[businessType] || businessType
  return (
    categories.find(
      (cat) => cat.name.toLowerCase() === targetName.toLowerCase(),
    ) ||
    categories[0] ||
    null
  )
}

function getRankedHotspots(cityData) {
  return [...(cityData.hotspots || [])].sort(
    (a, b) => b.opportunityScore - a.opportunityScore,
  )
}

function buildLocalBrief(cityData, businessType, focusedHotspot) {
  const rankedHotspots = getRankedHotspots(cityData)
  const mappedCategory = SECTOR_CATEGORY_MAP[businessType]
  const sectorHotspot =
    focusedHotspot ||
    (mappedCategory
      ? rankedHotspots.find(
          (spot) => spot.category.toLowerCase() === mappedCategory.toLowerCase(),
        )
      : null) ||
    rankedHotspots[0]

  const matchedCategory = getMatchedCategory(cityData, businessType)
  const topHotspot = sectorHotspot || rankedHotspots[0]
  const baseline = cityData.aiBaseline || {}

  const sectorPhrase =
    businessType === 'All Sectors'
      ? 'multi-sector Indian market entry'
      : `${businessType} expansion in India`

  const focusPhrase = focusedHotspot
    ? ` Focusing specifically on ${focusedHotspot.name} (${focusedHotspot.opportunityScore}/100) targets ${focusedHotspot.category.toLowerCase()} demand directly.`
    : topHotspot
      ? ` ${topHotspot.name} leads local viability at ${topHotspot.opportunityScore}/100.`
      : ''

  const verdict = `${cityData.name} scores ${cityData.opportunityScore}/100 for ${sectorPhrase}, supported by ${cityData.metrics.marketGrowth} market growth, ${cityData.metrics.avgCommercialRent} benchmark leases, and a ${cityData.metrics.footTrafficIndex}/100 foot traffic index.${focusPhrase}`

  const strengths = []
  if (focusedHotspot) {
    strengths.push(
      `${focusedHotspot.name} (${focusedHotspot.opportunityScore}/100): ${focusedHotspot.highlight}`,
    )
  }
  if (matchedCategory) {
    strengths.push(
      `${matchedCategory.name} holds ${matchedCategory.share}% market share with +${matchedCategory.growth}% YoY category growth.`,
    )
  }
  for (const item of baseline.strengths || []) {
    if (strengths.length < 3) strengths.push(item)
  }

  const risks = [
    `${cityData.metrics.competitionLevel} local competition paired with ${cityData.metrics.avgCommercialRent} commercial lease rates.`,
    ...(baseline.risks || []).slice(0, 2),
  ].slice(0, 3)

  const recommendedVentures = buildLocalVentures(
    cityData,
    businessType,
    topHotspot,
    matchedCategory,
  )

  const targetZone = topHotspot ? topHotspot.name : `${cityData.name} prime high street`
  const actionPlan = [
    `Shortlist 2–3 street-front or metro-linked sites in ${targetZone} benchmarking rent within ${cityData.metrics.avgCommercialRent}.`,
    `Validate weekday office vs. weekend consumer footfall for ${businessType === 'All Sectors' ? 'your target format' : businessType} before signing lock-in lease terms.`,
    `Launch an anchor concept (${recommendedVentures[0]?.title || 'pilot flagship'}) paired with UPI loyalty and hyperlocal delivery in ${cityData.name}.`,
  ]

  return {
    verdict,
    strengths,
    risks,
    recommendedVentures,
    actionPlan,
    source: 'local-engine',
  }
}

function buildLocalVentures(cityData, businessType, topHotspot, matchedCategory) {
  const zoneName = topHotspot?.name || cityData.name
  const sectorVentures = {
    'Cafes & F&B': [
      {
        title: 'All-Day Specialty Coffee & Artisanal Bakery',
        fitReason: `Captures morning office and evening social walk-ins in ${zoneName}.`,
      },
      {
        title: 'Modern Indian QSR & Craft Beverage Bar',
        fitReason: `High table turnover offsets ${cityData.metrics.avgCommercialRent} commercial rent.`,
      },
      {
        title: 'Hybrid Cloud Kitchen & Tasting Counter',
        fitReason: `Pairs dine-in visibility with Zomato/Swiggy delivery reach across ${cityData.name}.`,
      },
    ],
    Retail: [
      {
        title: 'Experiential D2C Flagship & Pickup Studio',
        fitReason: `Converts ${cityData.metrics.footTrafficIndex}/100 corridor footfall into omnichannel orders.`,
      },
      {
        title: 'Curated Lifestyle & Everyday Essentials Store',
        fitReason: `Strong fit for ${zoneName}'s repeat neighborhood catchment.`,
      },
      {
        title: 'Compact Modular Pop-Up Collective',
        fitReason: `Tests unit economics against ${cityData.metrics.avgCommercialRent} leases before flagship expansion.`,
      },
    ],
    'Tech & SaaS': [
      {
        title: 'Design-Led Boutique Coworking & Studio Hub',
        fitReason: `Monetizes ${cityData.name}'s ${cityData.metrics.startupDensity.toLowerCase()} Indian startup density.`,
      },
      {
        title: 'Enterprise AI Demo Lounge & Community Space',
        fitReason: `Anchors B2B founder meetups near ${zoneName}.`,
      },
      {
        title: 'Flexible Creator & Product Pod Suites',
        fitReason: `Captures hybrid teams seeking drop-in workspaces near metro transit.`,
      },
    ],
    'Health & Wellness': [
      {
        title: 'Boutique Pilates, Strength & Recovery Lab',
        fitReason: `Targets high-LTV recurring urban memberships in ${zoneName}.`,
      },
      {
        title: 'Preventative Diagnostics & Longevity Clinic',
        fitReason: `Aligns with +${matchedCategory?.growth ?? 16}% YoY wellness growth in ${cityData.name}.`,
      },
      {
        title: 'Functional Nutrition & Recovery Bar',
        fitReason: `Bundles retail supplements with post-workout foot traffic.`,
      },
    ],
  }

  if (sectorVentures[businessType]) {
    return sectorVentures[businessType]
  }

  const baselineTitles = cityData.aiBaseline?.recommendedBusinesses || [
    'Specialty Hospitality Flagship',
    'Boutique Wellness Studio',
    'Omnichannel Neighborhood Hub',
  ]

  return baselineTitles.slice(0, 3).map((title, index) => ({
    title,
    fitReason:
      index === 0
        ? `Top opportunity fit for ${zoneName} (${cityData.opportunityScore}/100 city score).`
        : `Well-positioned for ${cityData.metrics.marketGrowth} growth at ${cityData.metrics.avgCommercialRent}.`,
  }))
}

function buildLocalReply(cityData, question, { businessType, focusedHotspot }) {
  const q = question.toLowerCase()
  const rankedHotspots = getRankedHotspots(cityData)
  const topSpot = focusedHotspot || rankedHotspots[0]
  const runnerUp = rankedHotspots[1]
  const trend = cityData.monthlyTrend || []
  const trendFirst = trend[0]
  const trendLast = trend[trend.length - 1]
  const topGrowingCategory = [...(cityData.businessCategories || [])].sort(
    (a, b) => b.growth - a.growth,
  )[0]

  if (
    /neighborhood|hotspot|where|location|area|zone|district|launch spot|best place/.test(
      q,
    )
  ) {
    if (focusedHotspot) {
      const altSpot =
        rankedHotspots[0]?.name === focusedHotspot.name
          ? runnerUp
          : rankedHotspots[0]
      return `${focusedHotspot.name} is an excellent target in ${cityData.name} (${focusedHotspot.opportunityScore}/100 in ${focusedHotspot.category}): ${focusedHotspot.highlight} For a backup site, evaluate ${altSpot?.name} (${altSpot?.opportunityScore}/100).`
    }
    return `Top launch priority in ${cityData.name} is ${topSpot?.name} (${topSpot?.opportunityScore}/100, ${topSpot?.category}) — ${topSpot?.highlight} ${runnerUp ? `Runner-up is ${runnerUp.name} (${runnerUp.opportunityScore}/100), backed by ${cityData.metrics.footTrafficIndex}/100 citywide foot traffic.` : ''}`
  }

  if (/rent|cost|lease|price|budget|inr|rupee|₹|growth|outlook|trend|revenue/.test(q)) {
    const trendNote =
      trendFirst && trendLast
        ? `Demand index climbed from ${trendFirst.demandIndex} (${trendFirst.month}) to ${trendLast.demandIndex} (${trendLast.month}).`
        : ''
    return `Commercial leases in ${cityData.name} average ${cityData.metrics.avgCommercialRent}, balanced by ${cityData.metrics.marketGrowth} annual growth and ${cityData.metrics.footTrafficIndex}/100 foot traffic. ${trendNote} Focus on compact high-turnover footprints around ${topSpot?.name || 'prime high streets'} to protect unit economics.`
  }

  if (/competi|saturation|risk|tough|rival|challenge|barrier/.test(q)) {
    const primaryRisk =
      cityData.aiBaseline?.risks?.[0] ||
      'Lease costs and site visibility require disciplined unit economics.'
    return `Competition in ${cityData.name} is rated ${cityData.metrics.competitionLevel} across a ${cityData.metrics.startupDensity.toLowerCase()} Indian business ecosystem. Key risk to watch: ${primaryRisk} Positioning around ${businessType === 'All Sectors' ? topGrowingCategory?.name || 'underserved micro-niches' : businessType} in ${topSpot?.name || 'high-footfall strips'} avoids direct price wars.`
  }

  if (
    /cafe|coffee|food|f&b|restaurant|retail|shop|store|tech|saas|coworking|wellness|fitness|health|quick commerce|sector/.test(
      q,
    )
  ) {
    const matched =
      (cityData.businessCategories || []).find((cat) => {
        const lower = cat.name.toLowerCase()
        if (/cafe|coffee|food|f&b|restaurant/.test(q)) return lower.includes('cafe')
        if (/retail|shop|store/.test(q)) return lower.includes('retail')
        if (/tech|saas|coworking/.test(q)) return lower.includes('tech')
        if (/wellness|fitness|health/.test(q)) return lower.includes('health')
        if (/quick commerce|delivery/.test(q)) return lower.includes('quick')
        return false
      }) || getMatchedCategory(cityData, businessType)

    return `${matched?.name || businessType} accounts for ${matched?.share ?? 20}% of commercial activity in ${cityData.name} and is growing +${matched?.growth ?? 15}% YoY. Pair that demand with ${topSpot?.name || 'top-ranked corridors'} (${topSpot?.opportunityScore ?? cityData.opportunityScore}/100) while budgeting for ${cityData.metrics.avgCommercialRent} average rents.`
  }

  const ventureIdea =
    cityData.aiBaseline?.recommendedBusinesses?.[0] ||
    'a focused flagship concept'
  return `${cityData.name}, India holds an Opportunity Score of ${cityData.opportunityScore}/100 with ${cityData.metrics.marketGrowth} growth, ${cityData.metrics.avgCommercialRent} average rent, and ${cityData.metrics.competitionLevel} competition. For ${businessType}, prioritize ${topSpot?.name || 'central hubs'} (${topSpot?.opportunityScore ?? cityData.opportunityScore}/100) and consider ${ventureIdea}.`
}
