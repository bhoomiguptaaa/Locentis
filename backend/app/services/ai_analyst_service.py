from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.models.schemas import (
    AiChatMessage,
    AiChatResponse,
    AiComparisonVerdict,
    AiMemoResponse,
    AiStatusResponse,
    MetricWinners,
    NormalizedPOI,
    RecommendedConcept,
    RoadmapPhase,
    SavedSiteDetail,
    SiteAnalyzeResponse,
    SiteTradeoff,
)

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
FALLBACK_GEMINI_MODEL = "gemini-3.5-flash-lite"
DETERMINISTIC_MODEL_ID = "deterministic-spatial-v1"
GEMINI_TIMEOUT_SECONDS = 15.0
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

CATEGORY_LABELS: Dict[str, str] = {
    "cafe_fnb": "Cafes & F&B",
    "cloud_kitchen": "Cloud Kitchen",
    "retail": "Retail",
    "tech_coworking": "Tech & Coworking",
    "health_wellness": "Health & Wellness",
    "quick_commerce": "Quick Commerce",
}

CATEGORY_CONCEPTS: Dict[str, List[Tuple[str, str]]] = {
    "cafe_fnb": [
        (
            "Specialty Coffee & Work-Friendly Micro-Bakery",
            "Remote tech workers, students, and morning commuters",
        ),
        (
            "High-Throughput Regional QSR & Craft Beverage Bar",
            "Office lunch crowds and evening walk-in shoppers",
        ),
        (
            "Hybrid Dine-In Counter + Hyperlocal Cloud Kitchen",
            "Nearby apartment catchments and dine-in regulars",
        ),
    ],
    "cloud_kitchen": [
        (
            "Multi-Brand Bowl & Biryani Delivery Pod",
            "Dense apartment blocks, hostels, and late-night app orderers",
        ),
        (
            "Office Lunch Subscription & Healthy Meal Kitchen",
            "IT parks, hospitals, and weekday corporate clusters",
        ),
        (
            "Late-Night Desserts, Coffee & Snack Dispatch Kitchen",
            "College campuses and high-frequency delivery catchments",
        ),
    ],
    "retail": [
        (
            "Experiential D2C Flagship & Click-and-Collect Studio",
            "Brand-conscious urban shoppers and weekend mall visitors",
        ),
        (
            "Curated Everyday Lifestyle & Accessories Concept",
            "Repeat neighborhood shoppers and transit commuters",
        ),
        (
            "Compact Modular Pop-Up & Seasonal Showcase",
            "Impulse high-street browsers",
        ),
    ],
    "tech_coworking": [
        (
            "Design-Led Boutique Coworking & Startup Studio",
            "Early-stage founders, remote engineers, and product pods",
        ),
        (
            "Managed Enterprise Satellite Suites & Meeting Hub",
            "Hybrid corporate teams needing transit-linked day passes",
        ),
        (
            "Creator Lab & B2B Event Lounge",
            "Tech communities, SaaS sales teams, and independent consultants",
        ),
    ],
    "health_wellness": [
        (
            "Boutique Pilates, Mobility & Recovery Studio",
            "High-LTV urban professionals prioritizing preventative fitness",
        ),
        (
            "Preventative Diagnostics & Longevity Clinic",
            "Working executives and nearby residential families",
        ),
        (
            "Functional Nutrition & Post-Workout Recovery Bar",
            "Gym members and daily wellness commuters",
        ),
    ],
    "quick_commerce": [
        (
            "15-Minute Dark Store & Fresh Produce Micro-Hub",
            "Dense residential blocks and late-evening digital shoppers",
        ),
        (
            "Express Pharmacy, Wellness & Essentials Dispatch Node",
            "High-frequency household convenience buyers",
        ),
        (
            "Cold-Chain Beverage & Ready-to-Cook Fulfillment Pod",
            "Working couples, hostels, and IT campus residents",
        ),
    ],
}


def get_gemini_api_key() -> str:
    """Return configured Gemini API key, treating blank or placeholder values as unset."""
    raw = os.getenv("GEMINI_API_KEY", "").strip()
    if not raw or raw.lower().startswith("your_"):
        return ""
    return raw


def get_gemini_model() -> str:
    """Return configured Gemini model id, defaulting to gemini-4-hydrogen."""
    return os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL


def get_ai_status() -> AiStatusResponse:
    """Return safe configuration status without leaking credentials."""
    return AiStatusResponse(
        configured=bool(get_gemini_api_key()),
        model=get_gemini_model(),
    )


def _format_poi_list(pois: List[NormalizedPOI], limit: int = 5) -> str:
    if not pois:
        return "None detected within radius"
    return "; ".join(
        f"{p.name} ({p.osm_type}, {int(round(p.distance_m))}m)"
        for p in pois[:limit]
    )


def _format_rent_number(value: float) -> str:
    """Render rent figures without trailing .0 for readable ₹ citations."""
    numeric = float(value)
    if numeric.is_integer():
        return str(int(numeric))
    return f"{numeric:g}"


def _rent_grounding_line(rent: Any) -> str:
    """Describe rent with an explicit model-estimate vs. user-quoted label."""
    effective = getattr(rent, "effective_rent_inr_sqft", None)
    if effective is None:
        effective = rent.mid
    effective_str = _format_rent_number(effective)
    if getattr(rent, "source", "model_estimate") == "user_quoted":
        delta = getattr(rent, "delta_vs_estimate_pct", None)
        delta_txt = (
            f", {delta:+.1f}% vs. ₹{rent.mid}/sq.ft/mo model estimate"
            if delta is not None
            else f" vs. ₹{rent.mid}/sq.ft/mo model estimate"
        )
        return (
            f"User-Quoted Rent (landlord quote): ₹{effective_str}/sq.ft/mo{delta_txt} "
            f"(model range ₹{rent.min}–₹{rent.max}, {rent.city_tier}) — {rent.disclaimer}"
        )
    return (
        f"Model Estimated Rent (NOT a landlord quote): ₹{rent.min}–₹{rent.max}/sq.ft/mo "
        f"(Mid ₹{rent.mid}, {rent.city_tier}) — {rent.disclaimer}"
    )


def _build_site_grounding_context(site: SiteAnalyzeResponse) -> str:
    scoring = site.scoring
    sub = scoring.factor_breakdown.sub_scores
    rent = scoring.estimated_rent_inr_sqft
    city_label = site.location.city_name or "Indian Urban Location"
    category_label = CATEGORY_LABELS.get(site.business_category, site.business_category)

    quadrant_lines = ", ".join(
        f"{q_name}: anchors={q.demand_anchors}, competitors={q.competitors}, net_index={q.net_opportunity_index}"
        for q_name, q in scoring.quadrants.items()
    )
    pop = scoring.population
    pop_line = (
        f"Catchment Population ({pop.source}, {pop.dataset_year}): ~{pop.estimated_population:,} "
        f"residents ({pop.density_per_sqkm:,} people/km², tier={pop.density_tier}, "
        f"cells_sampled={pop.cells_sampled})"
        if pop is not None
        else "Catchment Population: unavailable"
    )

    return "\n".join(
        [
            f"Target Site: {city_label}, India (lat={site.location.lat:.5f}, lng={site.location.lng:.5f})",
            f"Category: {category_label} ({site.business_category}) | Radius: {site.radius_m}m",
            f"Locentis Viability Index (LVI): {scoring.viability_score}/100 (Grade {scoring.grade}, Confidence: {scoring.confidence})",
            pop_line,
            (
                f"Sub-Scores (0-100): Demand Pull={sub.demand_pull}, "
                f"Competitive Headroom={sub.competitive_headroom}, "
                f"Ecosystem Synergy={sub.ecosystem_synergy}, "
                f"Accessibility={sub.accessibility}"
            ),
            (
                f"Cannibalization (<200m rivals): {scoring.factor_breakdown.cannibalization_count} "
                f"(penalty={scoring.factor_breakdown.cannibalization_penalty} pts)"
            ),
            f"Risk Flags: {', '.join(scoring.risk_flags) if scoring.risk_flags else 'None'}",
            f"Directional Quadrants: {quadrant_lines}",
            f"Recommended Micro-Direction: {scoring.recommended_micro_direction} — {scoring.micro_direction_rationale}",
            _rent_grounding_line(rent),
            f"POI Counts: competitors={site.counts.competitors}, demand_anchors={site.counts.demand_anchors}, complementary={site.counts.complementary}, total={site.counts.total}",
            f"Nearest Competitors: {_format_poi_list(site.pois.competitors)}",
            f"Nearest Demand Anchors: {_format_poi_list(site.pois.demand_anchors)}",
            f"Nearest Complementary POIs: {_format_poi_list(site.pois.complementary)}",
        ]
    )


async def _call_gemini(
    api_key: str,
    contents: List[Dict[str, Any]],
    system_instruction: Optional[str] = None,
    response_mime_type: Optional[str] = None,
    temperature: float = 0.35,
    client: Optional[httpx.AsyncClient] = None,
) -> Tuple[str, str]:
    """Call Gemini REST API with automatic fallback when primary model returns 404/unsupported."""
    primary_model = get_gemini_model()
    models_to_try = [primary_model]
    if primary_model != FALLBACK_GEMINI_MODEL:
        models_to_try.append(FALLBACK_GEMINI_MODEL)

    generation_config: Dict[str, Any] = {"temperature": temperature}
    if response_mime_type:
        generation_config["responseMimeType"] = response_mime_type

    payload: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": generation_config,
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    async def _run(http_client: httpx.AsyncClient) -> Tuple[str, str]:
        for index, model_name in enumerate(models_to_try):
            url = f"{GEMINI_BASE_URL}/{model_name}:generateContent?key={api_key}"
            try:
                response = await http_client.post(url, json=payload)
                if response.status_code in (400, 404) and index == 0 and len(models_to_try) > 1:
                    continue
                response.raise_for_status()
                body = response.json()
                parts = body.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                text = "".join(
                    p.get("text", "") for p in parts if isinstance(p, dict)
                ).strip()
                if text:
                    return text, model_name
            except (httpx.HTTPError, ValueError, KeyError, IndexError):
                if index == 0 and len(models_to_try) > 1:
                    continue
                return "", primary_model
        return "", primary_model

    if client is not None:
        return await _run(client)

    async with httpx.AsyncClient(timeout=GEMINI_TIMEOUT_SECONDS) as managed_client:
        return await _run(managed_client)


def _clean_json_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```json\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^```\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_memo_json(
    raw_text: str,
    model_used: str,
) -> Optional[AiMemoResponse]:
    if not raw_text:
        return None
    try:
        data = json.loads(_clean_json_text(raw_text))
        if not isinstance(data, dict):
            return None
        return AiMemoResponse(
            executive_verdict=str(data["executive_verdict"]).strip(),
            micro_location_thesis=str(data["micro_location_thesis"]).strip(),
            strengths=[str(s).strip() for s in data["strengths"] if str(s).strip()][:4],
            risks=[str(r).strip() for r in data["risks"] if str(r).strip()][:4],
            mitigation_strategies=[
                str(m).strip() for m in data["mitigation_strategies"] if str(m).strip()
            ][:4],
            recommended_concepts=[
                RecommendedConcept(**item) for item in data["recommended_concepts"][:3]
            ],
            launch_roadmap_90d=[
                RoadmapPhase(**phase) for phase in data["launch_roadmap_90d"][:3]
            ],
            source="live-gemini",
            model=model_used,
        )
    except Exception:
        return None


def _build_deterministic_memo(site: SiteAnalyzeResponse) -> AiMemoResponse:
    scoring = site.scoring
    sub = scoring.factor_breakdown.sub_scores
    rent = scoring.estimated_rent_inr_sqft
    city_label = site.location.city_name or "this Indian catchment"
    cat_label = CATEGORY_LABELS.get(site.business_category, site.business_category)

    nearest_comp = site.pois.competitors[0] if site.pois.competitors else None
    nearest_anchor = site.pois.demand_anchors[0] if site.pois.demand_anchors else None
    nearest_syn = site.pois.complementary[0] if site.pois.complementary else None

    best_q = scoring.recommended_micro_direction
    best_q_metrics = scoring.quadrants[best_q]

    anchor_phrase = (
        f"anchored by {nearest_anchor.name} ({int(round(nearest_anchor.distance_m))}m)"
        if nearest_anchor
        else "with sparse nearby major transit/institutional anchors"
    )
    comp_phrase = (
        f"nearest direct rival {nearest_comp.name} sits {int(round(nearest_comp.distance_m))}m away"
        if nearest_comp
        else "zero direct competitors mapped inside the radius"
    )

    rent_effective = (
        rent.effective_rent_inr_sqft
        if rent.effective_rent_inr_sqft is not None
        else float(rent.mid)
    )
    rent_effective_str = _format_rent_number(rent_effective)
    rent_is_quoted = rent.source == "user_quoted"
    if rent_is_quoted:
        delta = rent.delta_vs_estimate_pct or 0.0
        if delta > 0:
            rent_position = f"{abs(delta):.1f}% above the local ₹{rent.mid}/sq.ft/mo model estimate"
        elif delta < 0:
            rent_position = f"{abs(delta):.1f}% below the local ₹{rent.mid}/sq.ft/mo model estimate"
        else:
            rent_position = f"in line with the local ₹{rent.mid}/sq.ft/mo model estimate"
        rent_exec_phrase = (
            f"User-quoted lease rent of ₹{rent_effective_str}/sq.ft/mo is {rent_position}"
        )
    else:
        rent_exec_phrase = (
            f"Model estimated commercial rent averages ₹{rent.mid}/sq.ft/mo (₹{rent.min}–₹{rent.max}) — "
            f"no landlord quote entered, so treat this as a model estimate only"
        )

    executive_verdict = (
        f"Target pin in {city_label} scores {scoring.viability_score}/100 (Grade {scoring.grade}, "
        f"{scoring.confidence} confidence) for {cat_label} within {site.radius_m}m, {anchor_phrase}. "
        f"{rent_exec_phrase}, favoring disciplined unit economics around the {best_q} micro-quadrant."
    )

    syn_phrase = (
        f"Adjacent cross-footfall from {nearest_syn.name} ({int(round(nearest_syn.distance_m))}m) "
        f"lifts ecosystem synergy ({sub.ecosystem_synergy}/100)."
        if nearest_syn
        else f"Ecosystem synergy stands at {sub.ecosystem_synergy}/100 across {site.counts.complementary} complementary POIs."
    )

    anchor_thesis_phrase = (
        f"led by {nearest_anchor.name} ({int(round(nearest_anchor.distance_m))}m)"
        if nearest_anchor
        else "with limited mapped anchor concentration"
    )
    pop = scoring.population
    pop_thesis_phrase = (
        f" Catchment population totals ~{pop.estimated_population:,} residents "
        f"({pop.density_per_sqkm:,} people/km²)."
        if pop is not None
        else ""
    )
    micro_location_thesis = (
        f"Within {site.radius_m}m of ({site.location.lat:.4f}°, {site.location.lng:.4f}°), "
        f"{site.counts.demand_anchors} demand anchors ({anchor_thesis_phrase}) generate a {sub.demand_pull}/100 Demand Pull while "
        f"{comp_phrase} ({site.counts.competitors} total rivals). "
        f"The {best_q} quadrant scores {best_q_metrics.net_opportunity_index}/100 net opportunity "
        f"({best_q_metrics.demand_anchors} anchors vs. {best_q_metrics.competitors} competitors). "
        f"{syn_phrase}{pop_thesis_phrase}"
    )

    strengths: List[str] = []
    if pop is not None and pop.density_tier in ("very_high", "high"):
        strengths.append(
            f"Dense catchment headcount of ~{pop.estimated_population:,} residents ({pop.density_per_sqkm:,} people/km²) anchors sustained order volume."
        )
    if nearest_anchor:
        strengths.append(
            f"Primary footfall driver {nearest_anchor.name} ({nearest_anchor.osm_type}) is {int(round(nearest_anchor.distance_m))}m from the pin (Demand Pull {sub.demand_pull}/100)."
        )
    else:
        strengths.append(
            f"Accessibility balance ({sub.accessibility}/100) supports neighborhood convenience positioning."
        )

    strengths.append(
        f"{best_q} quadrant offers the cleanest demand-to-competition gap ({best_q_metrics.net_opportunity_index}/100 net index)."
    )

    if nearest_syn:
        strengths.append(
            f"Cross-visitation potential alongside {nearest_syn.name} ({int(round(nearest_syn.distance_m))}m) and {site.counts.complementary} complementary venues."
        )
    else:
        strengths.append(
            f"Competitive headroom of {sub.competitive_headroom}/100 leaves room for differentiated {cat_label} positioning."
        )

    risks: List[str] = []
    if "HYPER_LOCAL_CANNIBALIZATION" in scoring.risk_flags and nearest_comp:
        risks.append(
            f"Hyper-local cannibalization: {nearest_comp.name} sits {int(round(nearest_comp.distance_m))}m away (within 200m), applying a -{scoring.factor_breakdown.cannibalization_penalty} pt headroom penalty."
        )
    elif nearest_comp:
        risks.append(
            f"Competitive pressure from {nearest_comp.name} ({int(round(nearest_comp.distance_m))}m) and {site.counts.competitors - 1} other category rivals."
        )

    if "LOW_ANCHOR_DENSITY" in scoring.risk_flags:
        risks.append(
            f"Low anchor density ({site.counts.demand_anchors} mapped anchors) requires proactive digital discovery rather than relying purely on walk-ins."
        )
    if "SATURATED_CATCHMENT" in scoring.risk_flags:
        risks.append(
            f"Saturated catchment ({site.counts.competitors} competitors) may compress customer acquisition margins."
        )
    if "SPARSE_OSM_DATA" in scoring.risk_flags:
        risks.append(
            f"Sparse OpenStreetMap coverage ({site.counts.total} POIs mapped); field verification is advised before lease lock-in."
        )
    if not risks:
        risks.append(
            f"{'User-quoted lease' if rent_is_quoted else 'Model rent benchmark'} at "
            f"₹{rent_effective_str}/sq.ft/mo ({rent.city_tier}) requires strong peak-hour throughput."
        )

    mitigation_strategies = [
        f"Prioritize storefront signage and street-facing frontage oriented toward the {best_q} quadrant ({best_q_metrics.demand_anchors} anchors).",
        (
            f"Keep fixed lease outlay at or below your quoted ₹{rent_effective_str}/sq.ft/mo to protect payback."
            if rent_is_quoted
            else f"Keep fixed lease outlay near or below the ₹{rent.mid}/sq.ft/mo model estimate by optimizing compact back-of-house footprint."
        ),
        (
            f"Differentiate product mix and loyalty pricing away from {nearest_comp.name}'s core hours."
            if nearest_comp
            else f"Pair walk-in conversion with UPI loyalty and local delivery radius expansion across {city_label}."
        ),
    ]

    concept_templates = CATEGORY_CONCEPTS.get(
        site.business_category,
        CATEGORY_CONCEPTS["cafe_fnb"],
    )
    anchor_ref = nearest_anchor.name if nearest_anchor else f"{best_q} catchment"
    recommended_concepts = [
        RecommendedConcept(
            title=title,
            target_audience=audience,
            positioning_why=(
                f"Captures {cat_label} demand flowing from {anchor_ref} while targeting "
                f"the {best_q} micro-direction ({best_q_metrics.net_opportunity_index}/100 gap) at "
                f"{'quoted ' if rent_is_quoted else 'estimated '}₹{rent_effective_str}/sq.ft/mo."
            ),
        )
        for title, audience in concept_templates
    ]

    launch_roadmap_90d = [
        RoadmapPhase(
            phase="Days 1–30: Site Audit & Lease Lock",
            focus="Physical footfall validation in target quadrant",
            actions=[
                f"Run peak weekday/weekend footfall counts along the {best_q} approach toward {anchor_ref}.",
                (
                    f"Reconcile the user-quoted ₹{rent_effective_str}/sq.ft/mo against the "
                    f"₹{rent.min}–₹{rent.max}/sq.ft/mo ({rent.city_tier}) model benchmark."
                    if rent_is_quoted
                    else f"Collect actual landlord quotes and benchmark against ₹{rent.min}–₹{rent.max}/sq.ft/mo ({rent.city_tier}) model estimate."
                ),
            ],
        ),
        RoadmapPhase(
            phase="Days 31–60: Fit-Out & Pre-Launch Seeding",
            focus="Compact unit buildout & hyperlocal awareness",
            actions=[
                f"Complete store fit-out, FSSAI/municipal licensing, and QR/UPI checkout readiness.",
                (
                    f"Launch geo-fenced opening offers targeting commuters passing {nearest_syn.name}."
                    if nearest_syn
                    else f"Seed hyperlocal geo-targeted previews within {site.radius_m}m."
                ),
            ],
        ),
        RoadmapPhase(
            phase="Days 61–90: Grand Opening & Retention",
            focus="Conversion velocity & repeat frequency",
            actions=[
                "Track morning vs. evening ticket mix and refine peak staffing hours.",
                "Monitor 30-day repeat customer share and neighborhood delivery radius ROI.",
            ],
        ),
    ]

    return AiMemoResponse(
        executive_verdict=executive_verdict,
        micro_location_thesis=micro_location_thesis,
        strengths=strengths[:3],
        risks=risks[:3],
        mitigation_strategies=mitigation_strategies[:3],
        recommended_concepts=recommended_concepts,
        launch_roadmap_90d=launch_roadmap_90d,
        source="deterministic-analyst",
        model=DETERMINISTIC_MODEL_ID,
    )


async def generate_investment_memo(
    site_analysis: SiteAnalyzeResponse,
    client: Optional[httpx.AsyncClient] = None,
) -> AiMemoResponse:
    """Generate a grounded investment-grade site memo via Gemini or deterministic fallback."""
    api_key = get_gemini_api_key()
    if api_key:
        context = _build_site_grounding_context(site_analysis)
        prompt = "\n".join(
            [
                "You are Locentis, an institutional Indian Commercial Real Estate & Location Intelligence Analyst.",
                "Produce an investment-grade site memo strictly grounded in the real OpenStreetMap POIs, distances, LVI scores, quadrant gaps, and INR rent figures below.",
                "Explicitly distinguish Model Estimated Rent vs. User-Quoted Rent, citing the exact ₹/sq.ft/mo figure and whether a landlord quote is above or below the local benchmark.",
                "Do NOT invent any POI names, distances, or statistics not present in the context.",
                "Return strictly valid JSON matching this schema:",
                "{",
                '  "executive_verdict": "2 crisp sentences citing LVI score, grade, top anchor, and INR rent",',
                '  "micro_location_thesis": "2-3 sentences explaining micro-catchment dynamics with real POI names and distances",',
                '  "strengths": ["3 concrete bullet points"],',
                '  "risks": ["2-3 concrete bullet points"],',
                '  "mitigation_strategies": ["3 actionable mitigation steps"],',
                '  "recommended_concepts": [{"title": "...", "target_audience": "...", "positioning_why": "..."}],',
                '  "launch_roadmap_90d": [{"phase": "Days 1–30: ...", "focus": "...", "actions": ["...", "..."]}]',
                "}",
                "Keep recommended_concepts to 3 items and launch_roadmap_90d to 3 phases (Days 1-30, 31-60, 61-90).",
                "",
                context,
            ]
        )

        raw_text, used_model = await _call_gemini(
            api_key=api_key,
            contents=[{"role": "user", "parts": [{"text": prompt}]}],
            response_mime_type="application/json",
            temperature=0.3,
            client=client,
        )
        parsed = _parse_memo_json(raw_text, used_model)
        if parsed is not None:
            return parsed

    return _build_deterministic_memo(site_analysis)


def _extract_citations(site: SiteAnalyzeResponse, text: str) -> List[str]:
    citations: List[str] = []
    lower_text = text.lower()
    all_pois = (
        list(site.pois.competitors[:5])
        + list(site.pois.demand_anchors[:5])
        + list(site.pois.complementary[:5])
    )
    for poi in all_pois:
        if poi.name.lower() in lower_text:
            citations.append(f"{poi.name} ({int(round(poi.distance_m))}m)")
        if len(citations) >= 4:
            break

    if not citations:
        citations.append(
            f"LVI {site.scoring.viability_score}/100 (Grade {site.scoring.grade})"
        )
        citations.append(
            f"Recommended Quadrant: {site.scoring.recommended_micro_direction}"
        )
    return citations


def _build_deterministic_chat_reply(
    site: SiteAnalyzeResponse,
    question: str,
) -> AiChatResponse:
    q = question.lower()
    scoring = site.scoring
    sub = scoring.factor_breakdown.sub_scores
    rent = scoring.estimated_rent_inr_sqft
    nearest_comp = site.pois.competitors[0] if site.pois.competitors else None
    nearest_anchor = site.pois.demand_anchors[0] if site.pois.demand_anchors else None
    best_q = scoring.recommended_micro_direction
    best_q_metrics = scoring.quadrants[best_q]

    citations: List[str] = []

    if re.search(r"compet|rival|threat|cannibal|saturation", q):
        if nearest_comp:
            top_rivals = ", ".join(
                f"{p.name} ({int(round(p.distance_m))}m)"
                for p in site.pois.competitors[:3]
            )
            citations.extend(
                f"{p.name} ({int(round(p.distance_m))}m)"
                for p in site.pois.competitors[:3]
            )
            reply = (
                f"There are {site.counts.competitors} competitors inside {site.radius_m}m, "
                f"led by {top_rivals}. Competitive Headroom is {sub.competitive_headroom}/100"
            )
            if scoring.factor_breakdown.cannibalization_count > 0:
                reply += (
                    f" (including a -{scoring.factor_breakdown.cannibalization_penalty} pt "
                    f"cannibalization penalty for {scoring.factor_breakdown.cannibalization_count} "
                    f"rival(s) within 200m)."
                )
            else:
                reply += ", with zero direct rivals inside the 200m hyper-local zone."
        else:
            citations.append(f"Competitive Headroom {sub.competitive_headroom}/100")
            reply = (
                f"No direct competitors were detected inside {site.radius_m}m, giving this pin "
                f"a {sub.competitive_headroom}/100 Competitive Headroom score."
            )
    elif re.search(r"quadrant|direction|micro|compass|ne|nw|se|sw|strongest", q):
        citations.append(
            f"{best_q} Quadrant ({best_q_metrics.net_opportunity_index}/100)"
        )
        if nearest_anchor:
            citations.append(
                f"{nearest_anchor.name} ({int(round(nearest_anchor.distance_m))}m)"
            )
        reply = (
            f"The {best_q} quadrant ranks strongest with a {best_q_metrics.net_opportunity_index}/100 "
            f"net opportunity index because it pairs {best_q_metrics.demand_anchors} demand anchors "
            f"and {best_q_metrics.complementary} complementary venues against only "
            f"{best_q_metrics.competitors} competitors. Orienting storefront visibility toward {best_q} "
            f"captures the widest uncontested demand gap."
        )
    elif re.search(r"rent|cost|lease|price|justif|footfall|anchor|worth|margin", q):
        rent_effective = (
            rent.effective_rent_inr_sqft
            if rent.effective_rent_inr_sqft is not None
            else float(rent.mid)
        )
        rent_effective_str = _format_rent_number(rent_effective)
        is_quoted = rent.source == "user_quoted"
        if is_quoted:
            delta = rent.delta_vs_estimate_pct or 0.0
            direction = "above" if delta > 0 else ("below" if delta < 0 else "in line with")
            citations.append(f"User-Quoted Rent ₹{rent_effective_str}/sq.ft/mo")
            rent_sentence = (
                f"Your user-quoted rent is ₹{rent_effective_str}/sq.ft/mo, "
                f"{abs(delta):.1f}% {direction} the ₹{rent.mid}/sq.ft/mo model benchmark "
                f"({rent.city_tier})."
            )
        else:
            citations.append(f"Model Rent Estimate ₹{rent.min}–₹{rent.max}/sq.ft/mo")
            rent_sentence = (
                f"Rent is a model estimate only at ₹{rent.min}–₹{rent.max}/sq.ft/mo "
                f"(midpoint ₹{rent.mid}, {rent.city_tier}); enter a landlord quote for accurate ROI."
            )
        if nearest_anchor:
            citations.append(
                f"{nearest_anchor.name} ({int(round(nearest_anchor.distance_m))}m)"
            )
        anchor_note = (
            f"nearest anchor {nearest_anchor.name} at {int(round(nearest_anchor.distance_m))}m"
            if nearest_anchor
            else f"{site.counts.demand_anchors} mapped anchors"
        )
        reply = (
            f"{rent_sentence} With Demand Pull at {sub.demand_pull}/100 driven by {anchor_note} "
            f"and LVI {scoring.viability_score}/100 (Grade {scoring.grade}), target compact footprints "
            f"to keep occupancy costs sustainable."
        )
    else:
        citations.append(f"LVI {scoring.viability_score}/100 (Grade {scoring.grade})")
        if nearest_anchor:
            citations.append(
                f"{nearest_anchor.name} ({int(round(nearest_anchor.distance_m))}m)"
            )
        if nearest_comp:
            citations.append(
                f"{nearest_comp.name} ({int(round(nearest_comp.distance_m))}m)"
            )
        rent_effective = (
            rent.effective_rent_inr_sqft
            if rent.effective_rent_inr_sqft is not None
            else float(rent.mid)
        )
        rent_effective_str = _format_rent_number(rent_effective)
        rent_phrase = (
            f"user-quoted rent ₹{rent_effective_str}/sq.ft/mo"
            if rent.source == "user_quoted"
            else f"model estimated rent around ₹{rent.mid}/sq.ft/mo"
        )
        reply = (
            f"This pin scores {scoring.viability_score}/100 (Grade {scoring.grade}) with "
            f"{site.counts.demand_anchors} demand anchors (Demand Pull {sub.demand_pull}/100), "
            f"{site.counts.competitors} competitors (Headroom {sub.competitive_headroom}/100), "
            f"and {rent_phrase}. Prioritize the {best_q} quadrant "
            f"({best_q_metrics.net_opportunity_index}/100 net opportunity)."
        )

    return AiChatResponse(
        reply=reply,
        citations=citations,
        source="deterministic-analyst",
        model=DETERMINISTIC_MODEL_ID,
    )


async def chat_with_spatial_analyst(
    site_analysis: SiteAnalyzeResponse,
    question: str,
    history: Optional[List[AiChatMessage]] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> AiChatResponse:
    """Answer an analyst question grounded in scanned OSM POIs and LVI scores."""
    trimmed = question.strip()
    api_key = get_gemini_api_key()

    if api_key and trimmed:
        context = _build_site_grounding_context(site_analysis)
        system_instruction = "\n".join(
            [
                "You are Locentis Spatial Analyst, an Indian commercial site selection advisor.",
                "Answer in 2 to 4 crisp, evidence-based sentences citing ONLY the real POI names, distances in meters, quadrant indices, LVI sub-scores, and INR rent figures provided below.",
                "Always label rent as Model Estimated Rent or User-Quoted Rent and state whether a quote is above or below the model benchmark.",
                "",
                context,
            ]
        )

        contents: List[Dict[str, Any]] = []
        for turn in (history or [])[-6:]:
            role = "user" if turn.role == "user" else "model"
            contents.append({"role": role, "parts": [{"text": turn.content}]})
        contents.append({"role": "user", "parts": [{"text": trimmed}]})

        reply_text, used_model = await _call_gemini(
            api_key=api_key,
            contents=contents,
            system_instruction=system_instruction,
            temperature=0.4,
            client=client,
        )
        if reply_text:
            return AiChatResponse(
                reply=reply_text,
                citations=_extract_citations(site_analysis, reply_text),
                source="live-gemini",
                model=used_model,
            )

    return _build_deterministic_chat_reply(site_analysis, trimmed)


def compute_metric_winners(sites: List[SavedSiteDetail]) -> MetricWinners:
    """Compute deterministic winners across key spatial and INR ROI dimensions."""
    highest_viability = max(sites, key=lambda s: s.viability_score)
    strongest_demand = max(
        sites,
        key=lambda s: s.site_analysis.scoring.factor_breakdown.sub_scores.demand_pull,
    )
    lowest_comp_pressure = max(
        sites,
        key=lambda s: s.site_analysis.scoring.factor_breakdown.sub_scores.competitive_headroom,
    )
    lowest_rent = min(sites, key=lambda s: s.estimated_rent_mid)

    profitable = [s for s in sites if s.payback_months is not None]
    fastest_payback = (
        min(profitable, key=lambda s: float(s.payback_months)) if profitable else None
    )

    return MetricWinners(
        highest_viability_id=highest_viability.id,
        strongest_demand_id=strongest_demand.id,
        lowest_competition_pressure_id=lowest_comp_pressure.id,
        lowest_rent_id=lowest_rent.id,
        fastest_payback_id=fastest_payback.id if fastest_payback else None,
    )


def _build_comparison_grounding_context(
    sites: List[SavedSiteDetail],
    winners: MetricWinners,
) -> str:
    blocks = []
    for idx, s in enumerate(sites, start=1):
        sub = s.site_analysis.scoring.factor_breakdown.sub_scores
        base = s.unit_economics.scenarios["base"]
        flags = ", ".join(s.site_analysis.scoring.risk_flags) or "None"
        payback_str = f"{s.payback_months} months" if s.payback_months is not None else "No Payback (Negative Net)"
        site_rent = s.site_analysis.scoring.estimated_rent_inr_sqft
        rent_tag = "User-Quoted" if site_rent.source == "user_quoted" else "Model-Estimated"
        blocks.append(
            f"Site {idx} [id={s.id}] \"{s.label}\" ({s.city_name}, {s.business_category}, {s.radius_m}m):\n"
            f"  LVI={s.viability_score}/100 (Grade {s.grade}) | DemandPull={sub.demand_pull}, "
            f"Headroom={sub.competitive_headroom}, Synergy={sub.ecosystem_synergy}, Access={sub.accessibility}\n"
            f"  POIs: competitors={s.site_analysis.counts.competitors}, anchors={s.site_analysis.counts.demand_anchors}, "
            f"complementary={s.site_analysis.counts.complementary} | RiskFlags={flags}\n"
            f"  Rent ({rent_tag}): ₹{s.estimated_rent_mid}/sq.ft/mo | BreakEven={s.break_even_orders_day}/day | "
            f"BaseNetProfit=₹{base.monthly_net_profit_inr}/mo | Payback={payback_str}"
        )

    blocks.append(
        "Deterministic Metric Winners: "
        f"highest_viability={winners.highest_viability_id}, "
        f"strongest_demand={winners.strongest_demand_id}, "
        f"lowest_competition_pressure={winners.lowest_competition_pressure_id}, "
        f"lowest_rent={winners.lowest_rent_id}, "
        f"fastest_payback={winners.fastest_payback_id or 'None'}"
    )
    return "\n\n".join(blocks)


def _parse_comparison_json(
    raw_text: str,
    sites: List[SavedSiteDetail],
    model_used: str,
) -> Optional[AiComparisonVerdict]:
    if not raw_text:
        return None
    valid_ids = {s.id for s in sites}
    try:
        data = json.loads(_clean_json_text(raw_text))
        if not isinstance(data, dict):
            return None
        rec_id = str(data.get("recommended_site_id", "")).strip()
        if rec_id not in valid_ids:
            return None
        tradeoffs = [
            SiteTradeoff(**item)
            for item in data.get("site_tradeoffs", [])
            if isinstance(item, dict) and item.get("site_id") in valid_ids
        ]
        if not tradeoffs:
            return None
        return AiComparisonVerdict(
            recommended_site_id=rec_id,
            headline=str(data["headline"]).strip(),
            comparison_summary=str(data["comparison_summary"]).strip(),
            site_tradeoffs=tradeoffs,
            decision_criteria=[
                str(c).strip()
                for c in data.get("decision_criteria", [])
                if str(c).strip()
            ][:4],
            source="live-gemini",
            model=model_used,
        )
    except Exception:
        return None


def _build_deterministic_comparison(
    sites: List[SavedSiteDetail],
    winners: MetricWinners,
) -> AiComparisonVerdict:
    def _composite_score(s: SavedSiteDetail) -> float:
        roi_pts = (
            35.0 * max(0.0, 1.0 - (float(s.payback_months) / 36.0))
            if s.payback_months is not None
            else 0.0
        )
        base_net = s.unit_economics.scenarios["base"].monthly_net_profit_inr
        profit_bonus = 5.0 if base_net > 0 else 0.0
        return (s.viability_score * 0.65) + roi_pts + profit_bonus

    ranked = sorted(sites, key=_composite_score, reverse=True)
    winner = ranked[0]
    runner_up = ranked[1]

    winner_payback = (
        f"{winner.payback_months}-month payback"
        if winner.payback_months is not None
        else "extended payback"
    )
    runner_payback = (
        f"{runner_up.payback_months} months"
        if runner_up.payback_months is not None
        else "negative net ROI"
    )

    headline = (
        f"{winner.label} leads overall site selection with LVI {winner.viability_score}/100 "
        f"(Grade {winner.grade}) and {winner_payback}."
    )

    def _rent_desc(site: SavedSiteDetail) -> str:
        site_rent = site.site_analysis.scoring.estimated_rent_inr_sqft
        tag = "user-quoted" if site_rent.source == "user_quoted" else "model-estimated"
        return f"{tag} ₹{int(round(site.estimated_rent_mid))}/sq.ft/mo"

    lowest_rent_site = next(s for s in sites if s.id == winners.lowest_rent_id)
    comparison_summary = (
        f"Comparing {len(sites)} shortlisted sites: {winner.label} ({winner.city_name}) "
        f"outperforms {runner_up.label} ({runner_up.viability_score}/100 LVI, {runner_payback}) "
        f"with {winner.site_analysis.counts.demand_anchors} demand anchors, "
        f"{winner.break_even_orders_day} break-even orders/day, and "
        f"{_rent_desc(winner)} rent. "
        f"{lowest_rent_site.label} offers the lowest lease figure at "
        f"{_rent_desc(lowest_rent_site)}."
    )

    tradeoffs: List[SiteTradeoff] = []
    for s in sites:
        sub = s.site_analysis.scoring.factor_breakdown.sub_scores
        flags = s.site_analysis.scoring.risk_flags

        if s.id == winners.highest_viability_id:
            best_for = f"Strongest overall spatial score ({s.viability_score}/100 LVI, {s.site_analysis.counts.demand_anchors} anchors)."
        elif s.id == winners.lowest_rent_id:
            best_for = f"Cost-efficient lease entry at {_rent_desc(s)}."
        elif s.id == winners.lowest_competition_pressure_id:
            best_for = f"Cleanest competitive headroom ({sub.competitive_headroom}/100) with lower rival saturation."
        else:
            best_for = f"Balanced {s.site_analysis.scoring.recommended_micro_direction} quadrant expansion ({sub.demand_pull}/100 demand pull)."

        if "HYPER_LOCAL_CANNIBALIZATION" in flags:
            key_risk = f"Hyper-local cannibalization within 200m ({s.site_analysis.counts.competitors} total rivals)."
        elif s.payback_months is None:
            key_risk = f"Negative Base ROI under {_rent_desc(s)} lease assumptions."
        elif "LOW_ANCHOR_DENSITY" in flags:
            key_risk = f"Low anchor density ({s.site_analysis.counts.demand_anchors} anchors); requires active marketing."
        else:
            key_risk = f"Requires {s.break_even_orders_day} orders/day to cover {_rent_desc(s)} rent."

        tradeoffs.append(
            SiteTradeoff(
                site_id=s.id,
                label=s.label,
                best_for=best_for,
                key_risk=key_risk,
            )
        )

    decision_criteria = [
        f"Viability vs. Execution Risk: {winner.label} holds Grade {winner.grade} ({winner.viability_score}/100).",
        f"Lease & Payback Efficiency: Break-even threshold of {winner.break_even_orders_day} orders/day vs. {_rent_desc(lowest_rent_site)} floor in {lowest_rent_site.label}.",
        "Micro-Direction Validation: Audit physical frontage in each site's recommended compass quadrant before lease signing.",
    ]

    return AiComparisonVerdict(
        recommended_site_id=winner.id,
        headline=headline,
        comparison_summary=comparison_summary,
        site_tradeoffs=tradeoffs,
        decision_criteria=decision_criteria,
        source="deterministic-analyst",
        model=DETERMINISTIC_MODEL_ID,
    )


async def compare_saved_sites(
    sites: List[SavedSiteDetail],
    client: Optional[httpx.AsyncClient] = None,
) -> AiComparisonVerdict:
    """Synthesize a comparative executive verdict across 2-3 shortlisted Indian sites."""
    winners = compute_metric_winners(sites)
    api_key = get_gemini_api_key()

    if api_key:
        context = _build_comparison_grounding_context(sites, winners)
        prompt = "\n".join(
            [
                "You are Locentis, an executive Indian Commercial Real Estate Investment Committee Analyst.",
                "Compare the 2-3 shortlisted candidate sites below and select the best single recommended_site_id strictly from the provided site IDs.",
                "Ground every comparison in the real LVI scores, sub-scores, risk flags, POI counts, INR rents, and payback months provided.",
                "Clearly label each site's rent as User-Quoted or Model-Estimated and note above/below-benchmark position where relevant.",
                "Return strictly valid JSON matching this schema:",
                "{",
                '  "recommended_site_id": "exact UUID from Site blocks above",',
                '  "headline": "1 crisp headline naming the winning site and key edge",',
                '  "comparison_summary": "2-3 sentences comparing LVI, rent, break-even orders, and payback across sites",',
                '  "site_tradeoffs": [{"site_id": "exact UUID", "label": "site label", "best_for": "concise advantage", "key_risk": "concise risk"}],',
                '  "decision_criteria": ["3 concrete criteria explaining the final choice"]',
                "}",
                "",
                context,
            ]
        )

        raw_text, used_model = await _call_gemini(
            api_key=api_key,
            contents=[{"role": "user", "parts": [{"text": prompt}]}],
            response_mime_type="application/json",
            temperature=0.3,
            client=client,
        )
        parsed = _parse_comparison_json(raw_text, sites, used_model)
        if parsed is not None:
            return parsed

    return _build_deterministic_comparison(sites, winners)
