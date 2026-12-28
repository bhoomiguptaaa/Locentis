from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.models.geo_semantic_schemas import (
    FactLedger,
    GeoFact,
    GroundingAudit,
    RejectedClaim,
    VerifiedClaim,
)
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
from app.services.claim_verifier import verify_claim_batch
from app.services.geo_retriever import (
    _tokenize,
    build_fact_ledger,
    compute_bm25_scores,
    detect_city_slug,
    retrieve_relevant_facts,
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

MEMO_REQUIRED_SECTIONS: Tuple[str, ...] = (
    "executive_verdict",
    "micro_location_thesis",
    "strengths",
    "risks",
    "mitigation_strategies",
)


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


def _format_rent_number(value: float) -> str:
    """Render rent figures without trailing .0 for readable INR citations."""
    numeric = float(value)
    if numeric.is_integer():
        return str(int(numeric))
    return f"{numeric:g}"


def _build_facts_prompt_block(facts: List[GeoFact]) -> str:
    """Format retrieved GeoFacts as ID-tagged evidence bullets for LLM grounding."""
    lines = []
    for fact in facts:
        lines.append(
            f"[{fact.fact_id}] ({fact.category}, ref={fact.source_ref}) {fact.statement}"
        )
    return "\n".join(lines)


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


def _default_concepts_and_roadmap(
    site: SiteAnalyzeResponse,
) -> Tuple[List[RecommendedConcept], List[RoadmapPhase]]:
    scoring = site.scoring
    rent = scoring.estimated_rent_inr_sqft
    city_label = site.location.city_name or "this Indian catchment"
    cat_label = CATEGORY_LABELS.get(site.business_category, site.business_category)

    nearest_anchor = site.pois.demand_anchors[0] if site.pois.demand_anchors else None
    nearest_syn = site.pois.complementary[0] if site.pois.complementary else None
    best_q = scoring.recommended_micro_direction
    best_q_metrics = scoring.quadrants[best_q]

    rent_effective = (
        rent.effective_rent_inr_sqft
        if rent.effective_rent_inr_sqft is not None
        else float(rent.mid)
    )
    rent_effective_str = _format_rent_number(rent_effective)
    rent_is_quoted = rent.source == "user_quoted"

    concept_templates = CATEGORY_CONCEPTS.get(
        site.business_category,
        CATEGORY_CONCEPTS["cafe_fnb"],
    )
    anchor_ref = nearest_anchor.name if nearest_anchor else f"{best_q} catchment"
    concepts = [
        RecommendedConcept(
            title=title,
            target_audience=audience,
            positioning_why=(
                f"Captures {cat_label} demand flowing from {anchor_ref} while targeting "
                f"the {best_q} micro-direction ({best_q_metrics.net_opportunity_index}/100 gap) at "
                f"{'user-quoted ' if rent_is_quoted else 'model-estimated '}₹{rent_effective_str}/sq.ft/mo."
            ),
        )
        for title, audience in concept_templates
    ]

    roadmap = [
        RoadmapPhase(
            phase="Days 1–30: Site Audit & Lease Lock",
            focus="Physical footfall validation in target quadrant",
            actions=[
                f"Run peak weekday/weekend footfall counts along the {best_q} approach toward {anchor_ref}.",
                (
                    f"Reconcile the user-quoted ₹{rent_effective_str}/sq.ft/mo against the "
                    f"₹{rent.min}–₹{rent.max}/sq.ft/mo ({rent.city_tier}) model estimate."
                    if rent_is_quoted
                    else f"Collect landlord lease quotes and benchmark against ₹{rent.min}–₹{rent.max}/sq.ft/mo ({rent.city_tier}) model estimate."
                ),
            ],
        ),
        RoadmapPhase(
            phase="Days 31–60: Fit-Out & Pre-Launch Seeding",
            focus="Compact unit buildout & hyperlocal awareness",
            actions=[
                "Complete store fit-out, FSSAI/municipal licensing, and QR/UPI checkout readiness.",
                (
                    f"Launch geo-fenced opening offers targeting commuters passing {nearest_syn.name}."
                    if nearest_syn
                    else f"Seed hyperlocal geo-targeted previews within {site.radius_m}m across {city_label}."
                ),
            ],
        ),
        RoadmapPhase(
            phase="Days 61–90: Grand Opening & Retention",
            focus="Conversion velocity & repeat frequency",
            actions=[
                "Track morning vs. evening ticket mix and refine peak staffing hours.",
                "Monitor 30-day repeat customer share and neighborhood catchment ROI.",
            ],
        ),
    ]
    return concepts, roadmap


def _build_deterministic_memo_claim_specs(
    site: SiteAnalyzeResponse,
    fact_map: Dict[str, GeoFact],
) -> List[Dict[str, Any]]:
    """Build deterministic claim payloads strictly grounded in retrieved GeoFacts."""
    scoring = site.scoring
    sub = scoring.factor_breakdown.sub_scores
    rent = scoring.estimated_rent_inr_sqft
    city_label = (site.location.city_name or "Indian Market Site").strip()
    cat_label = CATEGORY_LABELS.get(site.business_category, site.business_category)

    nearest_comp = site.pois.competitors[0] if site.pois.competitors else None
    nearest_anchor = site.pois.demand_anchors[0] if site.pois.demand_anchors else None
    nearest_syn = site.pois.complementary[0] if site.pois.complementary else None

    best_q = scoring.recommended_micro_direction
    best_q_metrics = scoring.quadrants[best_q]

    catchment_fact = fact_map.get("F-CATCHMENT")
    if catchment_fact and catchment_fact.values.get("service_mode") == "delivery":
        catch_phrase = (
            f"{catchment_fact.values.get('travel_time_min')}-min delivery isochrone "
            f"({catchment_fact.values.get('area_sqkm')} km²)"
        )
    else:
        catch_phrase = f"{site.radius_m}m walk-in radius"

    claims: List[Dict[str, Any]] = []

    # --- Section 1: Executive Verdict ---
    verdict_1_ids = ["F-SCORE-LVI"]
    if "F-CATCHMENT" in fact_map:
        verdict_1_ids.append("F-CATCHMENT")
    if nearest_anchor and "F-DIST-ANCHOR-1" in fact_map:
        verdict_1_ids.append("F-DIST-ANCHOR-1")
        anchor_phrase = (
            f"anchored by {nearest_anchor.name} ({int(round(nearest_anchor.distance_m))}m)"
        )
    else:
        anchor_phrase = "with modest nearby transit or institutional anchor density"

    claims.append(
        {
            "section": "executive_verdict",
            "fact_ids": verdict_1_ids,
            "text": (
                f"Target pin in {city_label} scores {scoring.viability_score}/100 (Grade {scoring.grade}, "
                f"{scoring.confidence} confidence) for {cat_label} within {catch_phrase}, {anchor_phrase}."
            ),
        }
    )

    rent_effective = (
        rent.effective_rent_inr_sqft
        if rent.effective_rent_inr_sqft is not None
        else float(rent.mid)
    )
    rent_effective_str = _format_rent_number(rent_effective)
    rent_is_quoted = rent.source == "user_quoted" and "F-RENT-QUOTED" in fact_map

    if rent_is_quoted:
        delta = rent.delta_vs_estimate_pct or 0.0
        if delta > 0:
            rent_pos = f"{abs(delta):.1f}% above the ₹{rent.mid}/sq.ft/mo model estimate"
        elif delta < 0:
            rent_pos = f"{abs(delta):.1f}% below the ₹{rent.mid}/sq.ft/mo model estimate"
        else:
            rent_pos = f"in line with the ₹{rent.mid}/sq.ft/mo model estimate"

        claims.append(
            {
                "section": "executive_verdict",
                "fact_ids": ["F-RENT-QUOTED", "F-RENT-EST", "F-QUAD-BEST"],
                "text": (
                    f"User-quoted lease rent of ₹{rent_effective_str}/sq.ft/mo is {rent_pos}, "
                    f"favoring execution around the {best_q} micro-quadrant."
                ),
            }
        )
    else:
        claims.append(
            {
                "section": "executive_verdict",
                "fact_ids": ["F-RENT-EST", "F-QUAD-BEST"],
                "text": (
                    f"Model estimated commercial rent averages ₹{rent.mid}/sq.ft/mo "
                    f"(₹{rent.min}–₹{rent.max}; model estimate only, not a landlord quote), "
                    f"favoring positioning toward the {best_q} micro-quadrant."
                ),
            }
        )

    # --- Section 2: Micro-Location Thesis ---
    thesis_1_ids = [
        fid
        for fid in (
            "F-CATCHMENT",
            "F-COUNT-ANCHOR",
            "F-SCORE-DEMAND",
            "F-COUNT-COMP",
        )
        if fid in fact_map
    ]
    if nearest_anchor and "F-DIST-ANCHOR-1" in fact_map:
        thesis_1_ids.append("F-DIST-ANCHOR-1")
        anchor_thesis = f"led by {nearest_anchor.name} ({int(round(nearest_anchor.distance_m))}m)"
    else:
        anchor_thesis = "with limited mapped anchor concentration"

    if nearest_comp and "F-DIST-COMP-1" in fact_map:
        thesis_1_ids.append("F-DIST-COMP-1")
        comp_thesis = (
            f"nearest direct rival {nearest_comp.name} sits "
            f"{int(round(nearest_comp.distance_m))}m away"
        )
    else:
        comp_thesis = "zero direct competitors mapped inside the catchment"

    claims.append(
        {
            "section": "micro_location_thesis",
            "fact_ids": thesis_1_ids or ["F-SCORE-LVI"],
            "text": (
                f"Across {catch_phrase}, {site.counts.demand_anchors} demand anchors ({anchor_thesis}) "
                f"generate a {sub.demand_pull}/100 Demand Pull while {comp_thesis} "
                f"({site.counts.competitors} total rivals)."
            ),
        }
    )

    thesis_2_ids = ["F-QUAD-BEST", "F-SCORE-SYNERGY", "F-COUNT-SYNERGY"]
    if nearest_syn and "F-DIST-SYNERGY-1" in fact_map:
        thesis_2_ids.append("F-DIST-SYNERGY-1")
        syn_phrase = (
            f"Adjacent cross-footfall from {nearest_syn.name} ({int(round(nearest_syn.distance_m))}m) "
            f"lifts ecosystem synergy to {sub.ecosystem_synergy}/100."
        )
    else:
        syn_phrase = (
            f"Ecosystem synergy stands at {sub.ecosystem_synergy}/100 across "
            f"{site.counts.complementary} complementary POIs."
        )

    claims.append(
        {
            "section": "micro_location_thesis",
            "fact_ids": [fid for fid in thesis_2_ids if fid in fact_map],
            "text": (
                f"The {best_q} quadrant scores {best_q_metrics.net_opportunity_index}/100 net opportunity "
                f"({best_q_metrics.demand_anchors} anchors vs. {best_q_metrics.competitors} competitors). "
                f"{syn_phrase}"
            ),
        }
    )

    pop = scoring.population
    if pop is not None and "F-POP-TOTAL" in fact_map:
        claims.append(
            {
                "section": "micro_location_thesis",
                "fact_ids": ["F-POP-TOTAL"],
                "text": (
                    f"Catchment population totals ~{pop.estimated_population:,} residents "
                    f"({pop.density_per_sqkm:,} people/km², {pop.density_tier} tier)."
                ),
            }
        )

    doc_facts = [f for f in fact_map.values() if f.category == "zoning_doc"]
    if doc_facts:
        lead_doc = doc_facts[0]
        claims.append(
            {
                "section": "micro_location_thesis",
                "fact_ids": [lead_doc.fact_id],
                "text": f"Local policy context ({lead_doc.fact_id}): {lead_doc.values.get('title', lead_doc.evidence.label)}.",
            }
        )

    # --- Section 3: Strengths ---
    strength_specs: List[Dict[str, Any]] = []
    if pop is not None and pop.density_tier in ("very_high", "high") and "F-POP-TOTAL" in fact_map:
        strength_specs.append(
            {
                "section": "strengths",
                "fact_ids": ["F-POP-TOTAL"],
                "text": (
                    f"Dense catchment headcount of ~{pop.estimated_population:,} residents "
                    f"({pop.density_per_sqkm:,} people/km²) supports sustained demand volume."
                ),
            }
        )
    if nearest_anchor and "F-DIST-ANCHOR-1" in fact_map:
        strength_specs.append(
            {
                "section": "strengths",
                "fact_ids": ["F-DIST-ANCHOR-1", "F-SCORE-DEMAND"],
                "text": (
                    f"Primary footfall driver {nearest_anchor.name} ({nearest_anchor.osm_type}) sits "
                    f"{int(round(nearest_anchor.distance_m))}m away (Demand Pull {sub.demand_pull}/100)."
                ),
            }
        )
    else:
        strength_specs.append(
            {
                "section": "strengths",
                "fact_ids": ["F-SCORE-ACCESS"],
                "text": (
                    f"Accessibility balance ({sub.accessibility}/100) supports neighborhood "
                    f"convenience positioning for {cat_label}."
                ),
            }
        )

    strength_specs.append(
        {
            "section": "strengths",
            "fact_ids": ["F-QUAD-BEST"],
            "text": (
                f"{best_q} quadrant offers the cleanest demand-to-competition gap "
                f"({best_q_metrics.net_opportunity_index}/100 net index)."
            ),
        }
    )

    if nearest_syn and "F-DIST-SYNERGY-1" in fact_map and "F-COUNT-SYNERGY" in fact_map:
        strength_specs.append(
            {
                "section": "strengths",
                "fact_ids": ["F-DIST-SYNERGY-1", "F-COUNT-SYNERGY"],
                "text": (
                    f"Cross-visitation potential alongside {nearest_syn.name} "
                    f"({int(round(nearest_syn.distance_m))}m) and {site.counts.complementary} complementary venues."
                ),
            }
        )
    else:
        strength_specs.append(
            {
                "section": "strengths",
                "fact_ids": ["F-SCORE-COMP"],
                "text": (
                    f"Competitive headroom of {sub.competitive_headroom}/100 leaves room for "
                    f"differentiated {cat_label} positioning."
                ),
            }
        )
    claims.extend(strength_specs[:3])

    # --- Section 4: Risks ---
    risk_specs: List[Dict[str, Any]] = []
    risk_facts = [f for f in fact_map.values() if f.category == "risk"]
    for rf in risk_facts[:3]:
        flag = str(rf.values.get("flag", ""))
        if flag == "HYPER_LOCAL_CANNIBALIZATION" and nearest_comp and "F-DIST-COMP-1" in fact_map:
            risk_specs.append(
                {
                    "section": "risks",
                    "fact_ids": [rf.fact_id, "F-DIST-COMP-1"],
                    "text": (
                        f"Hyper-local cannibalization: nearest rival {nearest_comp.name} sits "
                        f"{int(round(nearest_comp.distance_m))}m away, applying a "
                        f"-{scoring.factor_breakdown.cannibalization_penalty} pt headroom penalty."
                    ),
                }
            )
        else:
            risk_specs.append(
                {
                    "section": "risks",
                    "fact_ids": [rf.fact_id],
                    "text": rf.statement,
                }
            )

    if not risk_specs:
        if nearest_comp and "F-DIST-COMP-1" in fact_map and "F-COUNT-COMP" in fact_map:
            risk_specs.append(
                {
                    "section": "risks",
                    "fact_ids": ["F-DIST-COMP-1", "F-COUNT-COMP"],
                    "text": (
                        f"Competitive overlap with {nearest_comp.name} ({int(round(nearest_comp.distance_m))}m) "
                        f"across {site.counts.competitors} category rivals inside the catchment."
                    ),
                }
            )
        if rent_is_quoted:
            risk_specs.append(
                {
                    "section": "risks",
                    "fact_ids": ["F-RENT-QUOTED"],
                    "text": (
                        f"User-quoted lease commitment at ₹{rent_effective_str}/sq.ft/mo "
                        f"requires disciplined peak-hour order velocity."
                    ),
                }
            )
        else:
            risk_specs.append(
                {
                    "section": "risks",
                    "fact_ids": ["F-RENT-EST"],
                    "text": (
                        f"Model rent estimate of ₹{rent.min}–₹{rent.max}/sq.ft/mo is unverified "
                        f"against an actual landlord quote and should be field-checked."
                    ),
                }
            )
    claims.extend(risk_specs[:3])

    # --- Section 5: Mitigation Strategies ---
    claims.append(
        {
            "section": "mitigation_strategies",
            "fact_ids": ["F-QUAD-BEST"],
            "text": (
                f"Prioritize storefront signage and street-facing visibility oriented toward the "
                f"{best_q} quadrant ({best_q_metrics.demand_anchors} anchors)."
            ),
        }
    )

    if rent_is_quoted:
        claims.append(
            {
                "section": "mitigation_strategies",
                "fact_ids": ["F-RENT-QUOTED", "F-RENT-EST"],
                "text": (
                    f"Benchmark fixed lease outlay around your quoted ₹{rent_effective_str}/sq.ft/mo "
                    f"against the ₹{rent.mid}/sq.ft/mo model estimate by keeping back-of-house area compact."
                ),
            }
        )
    else:
        claims.append(
            {
                "section": "mitigation_strategies",
                "fact_ids": ["F-RENT-EST"],
                "text": (
                    f"Negotiate lease rates near or below the ₹{rent.mid}/sq.ft/mo model estimate "
                    f"(range ₹{rent.min}–₹{rent.max}) and replace with an actual quote before signing."
                ),
            }
        )

    if doc_facts:
        top_doc = doc_facts[0]
        first_rule = (top_doc.values.get("key_rules") or [top_doc.values.get("title", "")])[0]
        claims.append(
            {
                "section": "mitigation_strategies",
                "fact_ids": [top_doc.fact_id],
                "text": f"Complete compliance early per {top_doc.fact_id}: {first_rule}",
            }
        )
    elif nearest_comp and "F-DIST-COMP-1" in fact_map:
        claims.append(
            {
                "section": "mitigation_strategies",
                "fact_ids": ["F-DIST-COMP-1"],
                "text": (
                    f"Differentiate menu mix and daypart pricing from nearest competitor "
                    f"{nearest_comp.name} ({int(round(nearest_comp.distance_m))}m)."
                ),
            }
        )
    else:
        claims.append(
            {
                "section": "mitigation_strategies",
                "fact_ids": ["F-CATCHMENT"] if "F-CATCHMENT" in fact_map else ["F-SCORE-LVI"],
                "text": f"Pair walk-in conversion with UPI loyalty across {city_label} catchment corridors.",
            }
        )

    return claims


def _assemble_memo_from_verified_claims(
    *,
    site: SiteAnalyzeResponse,
    verified_claims: List[VerifiedClaim],
    audit: GroundingAudit,
    ledger: FactLedger,
    concepts: List[RecommendedConcept],
    roadmap: List[RoadmapPhase],
    source: str,
    model: str,
) -> AiMemoResponse:
    by_section: Dict[str, List[str]] = {sec: [] for sec in MEMO_REQUIRED_SECTIONS}
    for claim in verified_claims:
        if claim.section in by_section:
            by_section[claim.section].append(claim.text)

    return AiMemoResponse(
        executive_verdict=" ".join(by_section["executive_verdict"]).strip(),
        micro_location_thesis=" ".join(by_section["micro_location_thesis"]).strip(),
        strengths=by_section["strengths"][:4],
        risks=by_section["risks"][:4],
        mitigation_strategies=by_section["mitigation_strategies"][:4],
        recommended_concepts=concepts[:3],
        launch_roadmap_90d=roadmap[:3],
        source=source,  # type: ignore[arg-type]
        model=model,
        verified_claims=verified_claims,
        fact_ledger=ledger,
        grounding_audit=audit,
    )


def _build_deterministic_memo(
    site: SiteAnalyzeResponse,
    *,
    ledger: Optional[FactLedger] = None,
    retrieved_facts: Optional[List[GeoFact]] = None,
) -> AiMemoResponse:
    active_ledger = ledger or build_fact_ledger(site, query="", top_docs=4)
    active_facts = retrieved_facts or retrieve_relevant_facts(
        active_ledger, query="", intent="memo", max_facts=28
    )
    fact_map = {fact.fact_id: fact for fact in active_facts}
    raw_specs = _build_deterministic_memo_claim_specs(site, fact_map)
    verified_claims, _rejected, audit = verify_claim_batch(raw_specs, fact_map)
    concepts, roadmap = _default_concepts_and_roadmap(site)

    return _assemble_memo_from_verified_claims(
        site=site,
        verified_claims=verified_claims,
        audit=audit,
        ledger=active_ledger,
        concepts=concepts,
        roadmap=roadmap,
        source="deterministic-analyst",
        model=DETERMINISTIC_MODEL_ID,
    )


def _extract_raw_gemini_memo_claims(
    data: Dict[str, Any],
) -> List[Dict[str, Any]]:
    section_keys = (
        ("executive_verdict", "executive_verdict_claims"),
        ("micro_location_thesis", "micro_location_thesis_claims"),
        ("strengths", "strengths"),
        ("risks", "risks"),
        ("mitigation_strategies", "mitigation_strategies"),
    )
    raw_claims: List[Dict[str, Any]] = []
    idx = 0

    for section_name, json_key in section_keys:
        items = data.get(json_key)
        # Fallback keys if model used plain names instead of *_claims
        if items is None and json_key.endswith("_claims"):
            fallback_val = data.get(section_name)
            if isinstance(fallback_val, list):
                items = fallback_val
            elif isinstance(fallback_val, str) and fallback_val.strip():
                items = [{"text": fallback_val.strip(), "fact_ids": []}]

        if not isinstance(items, list):
            continue

        for entry in items[:4]:
            idx += 1
            if isinstance(entry, dict):
                raw_claims.append(
                    {
                        "claim_id": f"M-{idx}",
                        "section": section_name,
                        "text": str(entry.get("text", "") or "").strip(),
                        "fact_ids": entry.get("fact_ids") or [],
                    }
                )
            elif isinstance(entry, str) and entry.strip():
                raw_claims.append(
                    {
                        "claim_id": f"M-{idx}",
                        "section": section_name,
                        "text": entry.strip(),
                        "fact_ids": [],
                    }
                )

    return raw_claims


def _parse_and_verify_gemini_memo(
    raw_text: str,
    model_used: str,
    site: SiteAnalyzeResponse,
    ledger: FactLedger,
    retrieved_facts: List[GeoFact],
) -> Optional[AiMemoResponse]:
    if not raw_text:
        return None
    try:
        data = json.loads(_clean_json_text(raw_text))
        if not isinstance(data, dict):
            return None
    except ValueError:
        return None

    raw_claims = _extract_raw_gemini_memo_claims(data)
    if not raw_claims:
        return None

    fact_map = {fact.fact_id: fact for fact in retrieved_facts}
    verified_claims, rejected_claims, audit = verify_claim_batch(raw_claims, fact_map)

    default_concepts, default_roadmap = _default_concepts_and_roadmap(site)
    try:
        raw_concepts = data.get("recommended_concepts")
        concepts = (
            [RecommendedConcept(**item) for item in raw_concepts[:3]]
            if isinstance(raw_concepts, list) and raw_concepts
            else default_concepts
        )
    except Exception:
        concepts = default_concepts

    try:
        raw_roadmap = data.get("launch_roadmap_90d")
        roadmap = (
            [RoadmapPhase(**phase) for phase in raw_roadmap[:3]]
            if isinstance(raw_roadmap, list) and raw_roadmap
            else default_roadmap
        )
    except Exception:
        roadmap = default_roadmap

    # Ensure required sections are non-empty by refilling ONLY missing sections
    # from deterministic ledger-verified claims while preserving rejected_claims audit.
    present_sections = {claim.section for claim in verified_claims}
    missing_sections = [s for s in MEMO_REQUIRED_SECTIONS if s not in present_sections]
    if missing_sections:
        det_specs = [
            spec
            for spec in _build_deterministic_memo_claim_specs(site, fact_map)
            if spec["section"] in missing_sections
        ]
        det_verified, _det_rejected, _det_audit = verify_claim_batch(det_specs, fact_map)
        for offset, claim in enumerate(det_verified, start=len(verified_claims) + 1):
            claim.claim_id = f"M-FB-{offset}"
            verified_claims.append(claim)

    merged_cited: List[str] = []
    seen_cited = set()
    for claim in verified_claims:
        for fid in claim.fact_ids:
            if fid not in seen_cited:
                seen_cited.add(fid)
                merged_cited.append(fid)

    final_audit = GroundingAudit(
        total_claims_checked=audit.total_claims_checked,
        verified_claims_count=len(verified_claims),
        rejected_claims_count=len(rejected_claims),
        unsupported_claim_rate_pct=audit.unsupported_claim_rate_pct,
        retrieved_fact_ids=audit.retrieved_fact_ids,
        cited_fact_ids=merged_cited,
        rejected_claims=rejected_claims,
    )

    return _assemble_memo_from_verified_claims(
        site=site,
        verified_claims=verified_claims,
        audit=final_audit,
        ledger=ledger,
        concepts=concepts,
        roadmap=roadmap,
        source="live-gemini",
        model=model_used,
    )


async def generate_investment_memo(
    site_analysis: SiteAnalyzeResponse,
    client: Optional[httpx.AsyncClient] = None,
) -> AiMemoResponse:
    """Retrieve facts first, then generate and claim-verify an investment memo."""
    ledger = build_fact_ledger(site_analysis, query="", top_docs=4)
    retrieved_facts = retrieve_relevant_facts(
        ledger, query="", intent="memo", max_facts=28
    )

    api_key = get_gemini_api_key()
    if api_key:
        facts_block = _build_facts_prompt_block(retrieved_facts)
        prompt = "\n".join(
            [
                "You are Locentis, an institutional Indian Commercial Real Estate & Location Intelligence Analyst.",
                "Produce a claim-grounded investment memo using ONLY the numbered facts in the Retrieved Fact Ledger below.",
                "STRICT GROUNDING RULES:",
                "1. Every statement in executive_verdict_claims, micro_location_thesis_claims, strengths, risks, and mitigation_strategies MUST be an object: {\"text\": \"...\", \"fact_ids\": [\"F-...\"]}.",
                "2. Cite ONLY fact_ids that appear verbatim in the ledger below.",
                "3. Do NOT include any number (currency, distance, percentage, count, score) unless that exact number appears inside the cited fact_ids.",
                "4. Distinguish Model Estimated Rent (F-RENT-EST) vs. User-Quoted Rent (F-RENT-QUOTED) explicitly.",
                "Return strictly valid JSON matching this schema:",
                "{",
                '  "executive_verdict_claims": [{"text": "...", "fact_ids": ["F-SCORE-LVI"]}],',
                '  "micro_location_thesis_claims": [{"text": "...", "fact_ids": ["F-COUNT-ANCHOR"]}],',
                '  "strengths": [{"text": "...", "fact_ids": ["F-DIST-ANCHOR-1"]}],',
                '  "risks": [{"text": "...", "fact_ids": ["F-RISK-1"]}],',
                '  "mitigation_strategies": [{"text": "...", "fact_ids": ["F-QUAD-BEST"]}],',
                '  "recommended_concepts": [{"title": "...", "target_audience": "...", "positioning_why": "..."}],',
                '  "launch_roadmap_90d": [{"phase": "Days 1–30: ...", "focus": "...", "actions": ["...", "..."]}]',
                "}",
                "",
                "Retrieved Fact Ledger:",
                facts_block,
            ]
        )

        raw_text, used_model = await _call_gemini(
            api_key=api_key,
            contents=[{"role": "user", "parts": [{"text": prompt}]}],
            response_mime_type="application/json",
            temperature=0.25,
            client=client,
        )
        parsed = _parse_and_verify_gemini_memo(
            raw_text, used_model, site_analysis, ledger, retrieved_facts
        )
        if parsed is not None:
            return parsed

    return _build_deterministic_memo(
        site_analysis, ledger=ledger, retrieved_facts=retrieved_facts
    )


def _best_matching_doc_facts(
    doc_facts: List[GeoFact],
    question: str,
) -> List[GeoFact]:
    if not doc_facts:
        return []
    q_lower = question.lower()
    corpus = [_tokenize(f"{f.fact_id} {f.statement}") for f in doc_facts]
    bm25 = compute_bm25_scores(question, corpus)

    ranked: List[Tuple[float, int, GeoFact]] = []
    for idx, df in enumerate(doc_facts):
        score = bm25[idx]
        topic = str(df.values.get("topic", ""))
        if topic == "rent_norms" and re.search(r"deposit|escalation|cam\b|lease norm|rent norm", q_lower):
            score += 5.0
        elif topic == "heritage_restriction" and re.search(r"heritage|facade|walled|pink|signage", q_lower):
            score += 5.0
        elif topic == "parking_frontage" and re.search(r"parking|valet|setback|loading", q_lower):
            score += 5.0
        elif topic == "licensing" and re.search(r"fssai|fire|noc|lpg|clinic|biomedical|shop|trade|licen", q_lower):
            score += 5.0
        elif topic == "delivery_ops" and re.search(r"dark.?store|rider|staging|delivery ops|exhaust|noise", q_lower):
            score += 5.0
        elif topic == "zoning" and re.search(r"zoning|mixed.?use|commercial plot|occupancy|coworking", q_lower):
            score += 4.0
        ranked.append((round(score, 6), idx, df))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in ranked]


def _check_out_of_scope_trap(
    site: SiteAnalyzeResponse,
    question: str,
) -> Optional[str]:
    """Detect unsupported external telemetry traps or wrong-city regulatory traps."""
    q = question.lower()
    detected_city = detect_city_slug(
        lat=site.location.lat,
        lng=site.location.lng,
        city_name=site.location.city_name,
    )
    city_label = (site.location.city_name or "this scanned site").strip()

    wrong_city = None
    if detected_city != "jaipur" and re.search(
        r"\b(?:jaipur|pink city|walled city|jda|johari|c-scheme|vaishali nagar|malviya nagar)\b",
        q,
    ):
        wrong_city = "Jaipur"
    elif detected_city != "lucknow" and re.search(
        r"\b(?:lucknow|hazratganj|lda|gomti nagar|charbagh|aliganj|indira nagar)\b",
        q,
    ):
        wrong_city = "Lucknow"
    elif detected_city in ("lucknow", "jaipur") and re.search(
        r"\b(?:mumbai|bengaluru|bangalore|delhi|bmc|bbmp)\b", q
    ):
        wrong_city = "external cities"

    if wrong_city is not None:
        return (
            f"Strict city-isolated retrieval means this {city_label} scan has no local rules or metrics "
            f"for {wrong_city}. Only {city_label}'s LVI ({site.scoring.viability_score}/100, Grade "
            f"{site.scoring.grade}) and active local policy digests apply."
        )

    if re.search(
        r"cctv|pedestrian camera|camera count|exact daily pedestrian|exact pedestrian count|"
        r"zomato|swiggy|commission|take rate|property tax|tax rate|gst rate|"
        r"electricity bill|power bill|monthly.*bill|kwh|"
        r"brand sales|monthly sales|revenue does|outlet revenue|average order value of [a-z]+",
        q,
    ):
        return (
            f"Unavailable in spatial ledger: Locentis cannot verify unmapped live CCTV pedestrian counts, "
            f"aggregator commission percentages, future statutory tax rates, site utility bills, or private brand "
            f"sales figures for this location. Grounded evidence here is scoped to the site's LVI "
            f"({site.scoring.viability_score}/100, Grade {site.scoring.grade}) and scanned catchment data."
        )

    return None


def _build_deterministic_chat_claims(
    site: SiteAnalyzeResponse,
    question: str,
    fact_map: Dict[str, GeoFact],
) -> List[Dict[str, Any]]:
    """Construct verified deterministic chat claims strictly from retrieved_facts."""
    q = question.lower()
    scoring = site.scoring
    sub = scoring.factor_breakdown.sub_scores
    rent = scoring.estimated_rent_inr_sqft
    best_q = scoring.recommended_micro_direction
    best_q_metrics = scoring.quadrants[best_q]

    nearest_comp = site.pois.competitors[0] if site.pois.competitors else None
    nearest_anchor = site.pois.demand_anchors[0] if site.pois.demand_anchors else None

    # 1. Adversarial / cross-city / out-of-scope check
    refusal_text = _check_out_of_scope_trap(site, question)
    if refusal_text is not None:
        return [
            {
                "claim_id": "CHAT-1",
                "section": "chat",
                "fact_ids": ["F-SCORE-LVI"],
                "text": refusal_text,
            }
        ]

    claims: List[Dict[str, Any]] = []
    asks_docs = bool(
        re.search(
            r"zoning|heritage|facade|signage|permit|licen|fssai|fire|noc|lpg|parking|valet|"
            r"setback|byelaw|compliance|rule|dark.?store|rider|staging|deposit|escalation|"
            r"cam\b|biomedical|clinic|coworking|occupancy|municipal|shops?\s*&",
            q,
        )
    )
    asks_comp = bool(
        re.search(r"compet|rival|threat|cannibal|saturation|cluster|agglomeration|peer", q)
    )
    asks_rent = bool(
        re.search(r"\brent\b|lease|quoted|quote|benchmark|sqft|sq\.ft|cost|justif|worth", q)
    )
    asks_pop = bool(
        re.search(r"populat|resident|density|worldpop|people|household", q)
    )
    asks_catchment = bool(
        re.search(r"isochrone|catchment|delivery reach|travel time|area|km²|radius", q)
    )
    asks_anchors = bool(
        re.search(r"anchor|footfall|crowd|metro|station|mall|college|university|hospital|office|demand pull", q)
    )
    asks_quadrant = bool(
        re.search(r"quadrant|direction|compass|corner|frontage|\bne\b|\bnw\b|\bse\b|\bsw\b|north|south|east|west", q)
    )
    asks_score = bool(
        re.search(r"lvi|score|grade|weight|breakdown|sub.?score|risk|flag|summary|overall", q)
    )

    # 2. Local Policy / Zoning / Licensing Document Claims
    if asks_docs:
        doc_facts = [f for f in fact_map.values() if f.category == "zoning_doc"]
        for df in _best_matching_doc_facts(doc_facts, question)[:2]:
            rules = df.values.get("key_rules") or []
            rule_tail = f" Key rules: {' '.join(rules[:2])}" if rules else ""
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": [df.fact_id],
                    "text": (
                        f"Per {df.fact_id} ({df.values.get('title')}): "
                        f"{df.statement.split(': ', 1)[-1]}"
                        if ": " in df.statement
                        else f"Per {df.fact_id}: {df.statement}{rule_tail}"
                    ),
                }
            )

    # 3. Competitors & Cluster Dynamics
    if asks_comp:
        comp_facts = [
            fact_map[fid]
            for fid in ("F-DIST-COMP-1", "F-DIST-COMP-2", "F-DIST-COMP-3")
            if fid in fact_map
        ]
        comp_ids = [fid for fid in ("F-COUNT-COMP", "F-SCORE-COMP") if fid in fact_map] + [
            f.fact_id for f in comp_facts
        ]
        headroom_tail = (
            f", yielding a Competitive Headroom sub-score of {sub.competitive_headroom}/100"
            if "F-SCORE-COMP" in fact_map
            else ""
        )
        if comp_facts and "F-COUNT-COMP" in fact_map:
            rivals_txt = ", ".join(
                f"{f.values['name']} ({f.values['distance_m_rounded']}m)" for f in comp_facts
            )
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": comp_ids,
                    "text": (
                        f"There are {site.counts.competitors} direct competitors inside the catchment, "
                        f"led by {rivals_txt}{headroom_tail}."
                    ),
                }
            )
        elif "F-COUNT-COMP" in fact_map:
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": [fid for fid in ("F-COUNT-COMP", "F-SCORE-COMP") if fid in fact_map],
                    "text": (
                        f"{site.counts.competitors} direct competitors were detected{headroom_tail}."
                    ),
                }
            )

        if "F-CLUSTER-STATE" in fact_map:
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": ["F-CLUSTER-STATE"],
                    "text": fact_map["F-CLUSTER-STATE"].statement,
                }
            )

    # 4. Demand Anchors & Footfall Drivers
    if asks_anchors:
        anchor_facts = [
            fact_map[fid]
            for fid in ("F-DIST-ANCHOR-1", "F-DIST-ANCHOR-2", "F-DIST-ANCHOR-3")
            if fid in fact_map
        ]
        a_ids = [fid for fid in ("F-COUNT-ANCHOR", "F-SCORE-DEMAND") if fid in fact_map] + [
            f.fact_id for f in anchor_facts
        ]
        demand_clause = (
            f" generate a Demand Pull of {sub.demand_pull}/100"
            if "F-SCORE-DEMAND" in fact_map
            else " sit inside the catchment"
        )
        if anchor_facts and a_ids:
            anchors_txt = ", ".join(
                f"{f.values['name']} ({f.values['distance_m_rounded']}m)"
                for f in anchor_facts
            )
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": a_ids,
                    "text": (
                        f"{site.counts.demand_anchors} demand anchors{demand_clause}, led by {anchors_txt}."
                    ),
                }
            )
        elif a_ids:
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": a_ids,
                    "text": (
                        f"There are {site.counts.demand_anchors} demand anchors{demand_clause}."
                    ),
                }
            )

    # 5. Rent Benchmark vs. User-Quoted Override
    if asks_rent:
        rent_effective = (
            rent.effective_rent_inr_sqft
            if rent.effective_rent_inr_sqft is not None
            else float(rent.mid)
        )
        rent_effective_str = _format_rent_number(rent_effective)
        if rent.source == "user_quoted" and "F-RENT-QUOTED" in fact_map:
            delta = rent.delta_vs_estimate_pct or 0.0
            direction = "above" if delta > 0 else ("below" if delta < 0 else "equal to")
            rent_ids = [fid for fid in ("F-RENT-QUOTED", "F-RENT-EST") if fid in fact_map]
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": rent_ids,
                    "text": (
                        f"Your user-quoted landlord rent is ₹{rent_effective_str}/sq.ft/mo, "
                        f"{abs(delta):.1f}% {direction} the ₹{rent.mid}/sq.ft/mo model estimate "
                        f"(range ₹{rent.min}–₹{rent.max}/sq.ft/mo)."
                    ),
                }
            )
        elif "F-RENT-EST" in fact_map:
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": ["F-RENT-EST"],
                    "text": (
                        f"Model commercial rent estimate is ₹{rent.min}–₹{rent.max}/sq.ft/mo "
                        f"(midpoint ₹{rent.mid}/sq.ft/mo; model estimate only — enter an actual "
                        f"landlord quote for final ROI)."
                    ),
                }
            )

    # 6. WorldPop Population & Catchment Geometry
    if asks_pop and "F-POP-TOTAL" in fact_map:
        claims.append(
            {
                "section": "chat",
                "fact_ids": ["F-POP-TOTAL"],
                "text": fact_map["F-POP-TOTAL"].statement,
            }
        )

    if (asks_catchment or (asks_pop and "F-CATCHMENT" in fact_map)) and "F-CATCHMENT" in fact_map:
        claims.append(
            {
                "section": "chat",
                "fact_ids": ["F-CATCHMENT"],
                "text": fact_map["F-CATCHMENT"].statement,
            }
        )

    # 7. Directional Quadrants
    if asks_quadrant and "F-QUAD-BEST" in fact_map:
        claims.append(
            {
                "section": "chat",
                "fact_ids": ["F-QUAD-BEST"],
                "text": fact_map["F-QUAD-BEST"].statement,
            }
        )
        specific_qs = [
            fact_map[f"F-QUAD-{qk}"]
            for qk in ("NW", "NE", "SW", "SE")
            if f"F-QUAD-{qk}" in fact_map and qk != best_q
        ]
        if specific_qs:
            runner = max(
                specific_qs, key=lambda f: float(f.values.get("net_opportunity_index", 0.0))
            )
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": [runner.fact_id],
                    "text": runner.statement,
                }
            )

    # 8. Overall LVI / Sub-Scores / Weights / Default Summary
    if asks_score or not claims:
        if "F-SCORE-LVI" in fact_map:
            lvi_ids = ["F-SCORE-LVI"] + (["F-CATCHMENT"] if "F-CATCHMENT" in fact_map else [])
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": lvi_ids,
                    "text": (
                        f"{fact_map['F-SCORE-LVI'].statement} "
                        + (fact_map["F-CATCHMENT"].statement if "F-CATCHMENT" in fact_map else "")
                    ).strip(),
                }
            )

        sub_fact_ids = [
            fid
            for fid in (
                "F-SCORE-DEMAND",
                "F-SCORE-COMP",
                "F-SCORE-SYNERGY",
                "F-SCORE-ACCESS",
            )
            if fid in fact_map
        ]
        if sub_fact_ids and (asks_score or len(claims) < 2):
            sub_parts = [fact_map[fid].statement for fid in sub_fact_ids[:2]]
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": sub_fact_ids[:2],
                    "text": " ".join(sub_parts),
                }
            )

        if "F-QUAD-BEST" in fact_map and not asks_quadrant and len(claims) < 3:
            claims.append(
                {
                    "section": "chat",
                    "fact_ids": ["F-QUAD-BEST"],
                    "text": (
                        f"Best directional pocket is {best_q} ({best_q_metrics.net_opportunity_index}/100 "
                        f"net opportunity; {best_q_metrics.demand_anchors} anchors vs. "
                        f"{best_q_metrics.competitors} competitors)."
                    ),
                }
            )

        if not asks_rent and len(claims) < 3:
            if "F-RENT-QUOTED" in fact_map and rent.user_quoted_inr_sqft is not None:
                claims.append(
                    {
                        "section": "chat",
                        "fact_ids": ["F-RENT-QUOTED"],
                        "text": fact_map["F-RENT-QUOTED"].statement,
                    }
                )
            elif "F-RENT-EST" in fact_map:
                claims.append(
                    {
                        "section": "chat",
                        "fact_ids": ["F-RENT-EST"],
                        "text": fact_map["F-RENT-EST"].statement,
                    }
                )

    for idx, item in enumerate(claims, start=1):
        item["claim_id"] = f"CHAT-{idx}"

    return claims[:4]


def _build_deterministic_chat_reply(
    site: SiteAnalyzeResponse,
    question: str,
    *,
    ledger: Optional[FactLedger] = None,
    retrieved_facts: Optional[List[GeoFact]] = None,
    rejected_override: Optional[List[RejectedClaim]] = None,
    checked_override: Optional[int] = None,
) -> AiChatResponse:
    active_ledger = ledger or build_fact_ledger(site, query=question, top_docs=4)
    active_facts = retrieved_facts or retrieve_relevant_facts(
        active_ledger, query=question, intent="chat", max_facts=14
    )
    fact_map = {fact.fact_id: fact for fact in active_facts}

    raw_claims = _build_deterministic_chat_claims(site, question, fact_map)
    verified_claims, _rejected, audit = verify_claim_batch(raw_claims, fact_map)

    if rejected_override:
        total_checked = max(checked_override or len(rejected_override), len(rejected_override))
        final_audit = GroundingAudit(
            total_claims_checked=total_checked,
            verified_claims_count=len(verified_claims),
            rejected_claims_count=len(rejected_override),
            unsupported_claim_rate_pct=round(
                (len(rejected_override) / float(total_checked)) * 100.0, 1
            ),
            retrieved_fact_ids=audit.retrieved_fact_ids,
            cited_fact_ids=audit.cited_fact_ids,
            rejected_claims=rejected_override,
        )
    else:
        final_audit = audit

    reply = " ".join(claim.text for claim in verified_claims).strip()
    return AiChatResponse(
        reply=reply,
        citations=final_audit.cited_fact_ids,
        source="deterministic-analyst",
        model=DETERMINISTIC_MODEL_ID,
        verified_claims=verified_claims,
        fact_ledger=active_ledger,
        grounding_audit=final_audit,
    )


def _parse_and_verify_gemini_chat(
    raw_text: str,
    model_used: str,
    site: SiteAnalyzeResponse,
    question: str,
    ledger: FactLedger,
    retrieved_facts: List[GeoFact],
) -> Optional[AiChatResponse]:
    if not raw_text:
        return None
    try:
        data = json.loads(_clean_json_text(raw_text))
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        return None

    raw_claims: List[Dict[str, Any]] = []
    for idx, entry in enumerate(data["claims"][:6], start=1):
        if isinstance(entry, dict):
            raw_claims.append(
                {
                    "claim_id": f"GC-{idx}",
                    "section": "chat",
                    "text": str(entry.get("text", "") or "").strip(),
                    "fact_ids": entry.get("fact_ids") or [],
                }
            )
        elif isinstance(entry, str) and entry.strip():
            raw_claims.append(
                {
                    "claim_id": f"GC-{idx}",
                    "section": "chat",
                    "text": entry.strip(),
                    "fact_ids": [],
                }
            )

    if not raw_claims:
        return None

    fact_map = {fact.fact_id: fact for fact in retrieved_facts}
    verified_claims, rejected_claims, audit = verify_claim_batch(raw_claims, fact_map)

    if not verified_claims:
        return _build_deterministic_chat_reply(
            site,
            question,
            ledger=ledger,
            retrieved_facts=retrieved_facts,
            rejected_override=rejected_claims,
            checked_override=audit.total_claims_checked,
        )

    reply = " ".join(claim.text for claim in verified_claims).strip()
    return AiChatResponse(
        reply=reply,
        citations=audit.cited_fact_ids,
        source="live-gemini",
        model=model_used,
        verified_claims=verified_claims,
        fact_ledger=ledger,
        grounding_audit=audit,
    )


async def chat_with_spatial_analyst(
    site_analysis: SiteAnalyzeResponse,
    question: str,
    history: Optional[List[AiChatMessage]] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> AiChatResponse:
    """Retrieve facts first, then answer user question with claim-level verification."""
    trimmed = question.strip()
    ledger = build_fact_ledger(site_analysis, query=trimmed, top_docs=4)
    retrieved_facts = retrieve_relevant_facts(
        ledger, query=trimmed, intent="chat", max_facts=14
    )

    api_key = get_gemini_api_key()
    if api_key and trimmed:
        facts_block = _build_facts_prompt_block(retrieved_facts)
        system_instruction = "\n".join(
            [
                "You are Locentis Spatial Analyst, an Indian commercial site selection advisor.",
                "Respond STRICTLY with JSON: {\"claims\": [{\"text\": \"...\", \"fact_ids\": [\"F-...\"]}]}.",
                "GROUNDING RULES:",
                "1. Cite ONLY fact_ids from the Retrieved Fact Ledger below.",
                "2. Include ONLY numbers (INR rents, distances, counts, percentages, LVI scores) explicitly present in the cited fact_ids.",
                "3. Always label rent as Model Estimated Rent or User-Quoted Rent.",
                "4. If the question asks for information absent from the ledger (such as live CCTV pedestrian counts, aggregator commission %, future tax rates, utility bills, brand sales, or rules from another city), return ONE claim citing [\"F-SCORE-LVI\"] clearly stating the metric is unavailable without inventing any number.",
                "",
                "Retrieved Fact Ledger:",
                facts_block,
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
            response_mime_type="application/json",
            temperature=0.25,
            client=client,
        )
        parsed = _parse_and_verify_gemini_chat(
            reply_text, used_model, site_analysis, trimmed, ledger, retrieved_facts
        )
        if parsed is not None:
            return parsed

    return _build_deterministic_chat_reply(
        site_analysis, trimmed, ledger=ledger, retrieved_facts=retrieved_facts
    )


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
