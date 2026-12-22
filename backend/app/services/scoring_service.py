import math
from typing import Any, Dict, List, Optional, Tuple

from app.models.schemas import (
    CompassQuadrant,
    FactorBreakdown,
    FactorContributions,
    QuadrantMetrics,
    RentEstimate,
    ScoringResult,
    ScoringWeights,
    SubScores,
)

DEFAULT_WEIGHTS = ScoringWeights()
CANNIBALIZATION_RADIUS_M = 200.0
CANNIBALIZATION_STEP_PENALTY = 10.0
CANNIBALIZATION_MAX_PENALTY = 30.0

QUADRANT_ORDER: Tuple[CompassQuadrant, ...] = ("NE", "NW", "SE", "SW")

TIER_1_ANCHORS = {
    "station",
    "subway_entrance",
    "mall",
    "university",
    "department_store",
    "marketplace",
}
TIER_2_ANCHORS = {
    "hospital",
    "college",
    "commercial",
    "clinic",
    "halt",
}
TIER_3_ANCHORS = {
    "bus_station",
    "platform",
    "tram_stop",
    "it",
    "company",
    "coworking",
    "government",
}
TRANSIT_ANCHOR_VALUES = {
    "station",
    "subway_entrance",
    "bus_station",
    "halt",
    "tram_stop",
    "platform",
}

INDIAN_CITY_RENT_BENCHMARKS: Dict[str, Tuple[int, str]] = {
    "mumbai": (185, "Tier-1 Metro Core"),
    "new delhi": (155, "Tier-1 Metro Core"),
    "delhi": (155, "Tier-1 Metro Core"),
    "gurugram": (120, "Tier-1 NCR Hub"),
    "gurgaon": (120, "Tier-1 NCR Hub"),
    "noida": (110, "Tier-1 NCR Hub"),
    "bengaluru": (115, "Tier-1 Tech Metro"),
    "bangalore": (115, "Tier-1 Tech Metro"),
    "chennai": (105, "Tier-1 Metro"),
    "hyderabad": (95, "Tier-1 Tech Metro"),
    "kolkata": (95, "Tier-1 Metro"),
    "pune": (88, "Tier-2 Growth Metro"),
    "ahmedabad": (80, "Tier-2 Growth Hub"),
    "chandigarh": (78, "Tier-2 Growth Hub"),
    "kochi": (72, "Tier-2 Growth Hub"),
    "surat": (68, "Tier-2 Growth Hub"),
    "jaipur": (65, "Tier-2 Growth Hub"),
    "lucknow": (62, "Tier-2 Growth Hub"),
    "indore": (58, "Tier-2 Growth Hub"),
}


def decay_weight(distance_m: float, radius_m: int, decay_lambda: float) -> float:
    """Compute exponential distance-decay weight: exp(-lambda * (d / radius_m))."""
    ratio = max(0.0, float(distance_m)) / max(float(radius_m), 1.0)
    return math.exp(-decay_lambda * ratio)


def get_anchor_tier_multiplier(osm_type: str) -> float:
    """Return footfall tier multiplier for a demand_anchor OSM tag."""
    parts = osm_type.split(":", 1)
    key = parts[0]
    val = parts[1] if len(parts) > 1 else ""

    if val in TIER_1_ANCHORS:
        return 1.6
    if val in TIER_2_ANCHORS:
        return 1.3
    if key == "office" or val in TIER_3_ANCHORS:
        return 1.0
    return 0.9


def normalize_weights(weights: Optional[ScoringWeights]) -> ScoringWeights:
    """Normalize factor weights so their sum equals 1.0."""
    raw = weights or DEFAULT_WEIGHTS
    total = raw.demand + raw.competition + raw.synergy + raw.accessibility
    if total <= 0.0:
        return DEFAULT_WEIGHTS

    w_demand = round(raw.demand / total, 6)
    w_comp = round(raw.competition / total, 6)
    w_syn = round(raw.synergy / total, 6)
    w_acc = round(1.0 - (w_demand + w_comp + w_syn), 6)

    return ScoringWeights(
        demand=w_demand,
        competition=w_comp,
        synergy=w_syn,
        accessibility=max(0.0, w_acc),
    )


def assign_grade(viability_score: float) -> str:
    """Map numeric 0-100 Locentis Viability Index to an executive letter grade."""
    if viability_score >= 85.0:
        return "A+"
    if viability_score >= 75.0:
        return "A"
    if viability_score >= 65.0:
        return "B+"
    if viability_score >= 55.0:
        return "B"
    if viability_score >= 40.0:
        return "C"
    return "D"


def determine_confidence(total_pois: int) -> str:
    """Determine confidence level from observed OSM POI density."""
    if total_pois >= 15:
        return "high"
    if total_pois >= 6:
        return "medium"
    return "low"


def _classify_quadrant(
    origin_lat: float,
    origin_lng: float,
    poi_lat: float,
    poi_lng: float,
) -> CompassQuadrant:
    ns = "N" if poi_lat >= origin_lat else "S"
    ew = "E" if poi_lng >= origin_lng else "W"
    return f"{ns}{ew}"  # type: ignore[return-value]


def compute_quadrant_analysis(
    origin_lat: float,
    origin_lng: float,
    radius_m: int,
    pois: Dict[str, List[Dict[str, Any]]],
) -> Tuple[Dict[CompassQuadrant, QuadrantMetrics], CompassQuadrant, str]:
    """Partition all POIs into NE/NW/SE/SW quadrants and identify strongest demand gap."""
    acc: Dict[CompassQuadrant, Dict[str, float]] = {
        q: {
            "competitors": 0,
            "demand_anchors": 0,
            "complementary": 0,
            "anchor_mass": 0.0,
            "comp_mass": 0.0,
            "syn_mass": 0.0,
        }
        for q in QUADRANT_ORDER
    }

    for poi in pois.get("competitors", []):
        q = _classify_quadrant(origin_lat, origin_lng, float(poi["lat"]), float(poi["lng"]))
        acc[q]["competitors"] += 1
        acc[q]["comp_mass"] += decay_weight(float(poi["distance_m"]), radius_m, 2.8)

    for poi in pois.get("demand_anchors", []):
        q = _classify_quadrant(origin_lat, origin_lng, float(poi["lat"]), float(poi["lng"]))
        acc[q]["demand_anchors"] += 1
        tier = get_anchor_tier_multiplier(str(poi.get("osm_type", "")))
        acc[q]["anchor_mass"] += tier * decay_weight(float(poi["distance_m"]), radius_m, 2.5)

    for poi in pois.get("complementary", []):
        q = _classify_quadrant(origin_lat, origin_lng, float(poi["lat"]), float(poi["lng"]))
        acc[q]["complementary"] += 1
        acc[q]["syn_mass"] += decay_weight(float(poi["distance_m"]), radius_m, 2.3)

    quadrants: Dict[CompassQuadrant, QuadrantMetrics] = {}
    for q in QUADRANT_ORDER:
        item = acc[q]
        raw_index = 50.0 + 18.0 * (
            item["anchor_mass"] + 0.4 * item["syn_mass"] - 0.9 * item["comp_mass"]
        )
        net_index = round(max(0.0, min(100.0, raw_index)), 1)
        quadrants[q] = QuadrantMetrics(
            quadrant=q,
            competitors=int(item["competitors"]),
            demand_anchors=int(item["demand_anchors"]),
            complementary=int(item["complementary"]),
            net_opportunity_index=net_index,
        )

    best_quadrant = max(
        QUADRANT_ORDER,
        key=lambda q: (
            quadrants[q].net_opportunity_index,
            quadrants[q].demand_anchors,
            -quadrants[q].competitors,
            -QUADRANT_ORDER.index(q),
        ),
    )

    best = quadrants[best_quadrant]
    rationale = (
        f"{best_quadrant} quadrant leads with a {best.net_opportunity_index}/100 "
        f"net opportunity index ({best.demand_anchors} demand anchors vs. "
        f"{best.competitors} competitors)."
    )
    return quadrants, best_quadrant, rationale


def estimate_indian_rent_inr(
    city_name: Optional[str],
    total_pois: int,
    demand_pull: float,
) -> RentEstimate:
    """Estimate commercial lease range in INR/sq.ft/mo from Indian city tier and local density."""
    normalized_city = (city_name or "").strip().lower()
    base_mid, city_tier = INDIAN_CITY_RENT_BENCHMARKS.get(
        normalized_city,
        (75, "Indian Urban Baseline"),
    )

    if total_pois < 4:
        density_factor = 0.92
    else:
        density_factor = 1.0 + min(0.32, 0.012 * total_pois + 0.001 * demand_pull)

    mid = int(round(base_mid * density_factor))
    min_rent = max(35, int(round(mid * 0.8)))
    max_rent = int(round(mid * 1.25))

    return RentEstimate(
        min=min_rent,
        mid=mid,
        max=max_rent,
        currency="INR",
        unit="₹/sq.ft/mo",
        city_tier=city_tier,
        is_model_estimate=True,
    )


def score_site(
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
    pois: Dict[str, List[Dict[str, Any]]],
    city_name: Optional[str] = None,
    weights: Optional[ScoringWeights] = None,
) -> ScoringResult:
    """Compute the deterministic Locentis Viability Index, sub-scores, quadrants, and rent estimate."""
    _ = business_category  # Reserved for future category-specific calibration hooks.
    competitors = pois.get("competitors", [])
    demand_anchors = pois.get("demand_anchors", [])
    complementary = pois.get("complementary", [])
    total_pois = len(competitors) + len(demand_anchors) + len(complementary)

    # 1. Demand Pull (0-100)
    weighted_anchor_mass = sum(
        get_anchor_tier_multiplier(str(p.get("osm_type", "")))
        * decay_weight(float(p["distance_m"]), radius_m, decay_lambda=2.6)
        for p in demand_anchors
    )
    demand_pull = round(100.0 * (1.0 - math.exp(-0.28 * weighted_anchor_mass)), 2)

    # 2. Competitive Headroom (0-100) with hyper-local cannibalization penalty
    weighted_competitor_mass = sum(
        decay_weight(float(p["distance_m"]), radius_m, decay_lambda=3.0)
        for p in competitors
    )
    close_competitors = sum(
        1 for p in competitors if float(p["distance_m"]) <= CANNIBALIZATION_RADIUS_M
    )
    cannibalization_penalty = round(
        min(CANNIBALIZATION_MAX_PENALTY, close_competitors * CANNIBALIZATION_STEP_PENALTY),
        2,
    )
    base_headroom = 100.0 * math.exp(-0.14 * weighted_competitor_mass)
    competitive_headroom = round(
        max(0.0, min(100.0, base_headroom - cannibalization_penalty)),
        2,
    )

    # 3. Ecosystem Synergy (0-100)
    weighted_synergy_mass = sum(
        decay_weight(float(p["distance_m"]), radius_m, decay_lambda=2.4)
        for p in complementary
    )
    ecosystem_synergy = round(100.0 * (1.0 - math.exp(-0.25 * weighted_synergy_mass)), 2)

    # 4. Accessibility (0-100): nearest anchor proximity + demand-to-competition balance
    if demand_anchors:
        nearest_anchor = min(demand_anchors, key=lambda p: float(p["distance_m"]))
        nearest_dist = float(nearest_anchor["distance_m"])
        proximity_score = 100.0 * math.exp(
            -1.8 * (nearest_dist / max(float(radius_m), 1.0))
        )
        nearest_val = str(nearest_anchor.get("osm_type", "")).split(":", 1)[-1]
        if nearest_val in TRANSIT_ANCHOR_VALUES:
            proximity_score = min(100.0, proximity_score * 1.1)
    else:
        proximity_score = 0.0

    balance_score = 100.0 * (
        (weighted_anchor_mass + 0.5)
        / (weighted_anchor_mass + weighted_competitor_mass + 1.0)
    )
    accessibility = round(
        max(0.0, min(100.0, 0.65 * proximity_score + 0.35 * balance_score)),
        2,
    )

    norm_w = normalize_weights(weights)
    c_demand = round(norm_w.demand * demand_pull, 2)
    c_comp = round(norm_w.competition * competitive_headroom, 2)
    c_syn = round(norm_w.synergy * ecosystem_synergy, 2)
    c_acc = round(norm_w.accessibility * accessibility, 2)

    viability_score = round(
        max(0.0, min(100.0, c_demand + c_comp + c_syn + c_acc)),
        2,
    )

    risk_flags: List[str] = []
    if close_competitors >= 1:
        risk_flags.append("HYPER_LOCAL_CANNIBALIZATION")
    if len(demand_anchors) < 2 or demand_pull < 35.0:
        risk_flags.append("LOW_ANCHOR_DENSITY")
    if competitive_headroom < 45.0 or len(competitors) >= 12:
        risk_flags.append("SATURATED_CATCHMENT")
    if total_pois < 5:
        risk_flags.append("SPARSE_OSM_DATA")

    quadrants, best_direction, rationale = compute_quadrant_analysis(
        origin_lat=lat,
        origin_lng=lng,
        radius_m=radius_m,
        pois=pois,
    )
    rent_estimate = estimate_indian_rent_inr(
        city_name=city_name,
        total_pois=total_pois,
        demand_pull=demand_pull,
    )

    return ScoringResult(
        viability_score=viability_score,
        grade=assign_grade(viability_score),
        confidence=determine_confidence(total_pois),
        risk_flags=risk_flags,
        factor_breakdown=FactorBreakdown(
            sub_scores=SubScores(
                demand_pull=demand_pull,
                competitive_headroom=competitive_headroom,
                ecosystem_synergy=ecosystem_synergy,
                accessibility=accessibility,
            ),
            normalized_weights=norm_w,
            contributions=FactorContributions(
                demand=c_demand,
                competition=c_comp,
                synergy=c_syn,
                accessibility=c_acc,
            ),
            cannibalization_count=close_competitors,
            cannibalization_penalty=cannibalization_penalty,
        ),
        quadrants=quadrants,
        recommended_micro_direction=best_direction,
        micro_direction_rationale=rationale,
        estimated_rent_inr_sqft=rent_estimate,
    )
