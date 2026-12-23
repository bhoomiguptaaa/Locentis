from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from app.models.schemas import (
    AgglomerationConfig,
    BusinessCategory,
    CategoryProfileDetail,
    CategoryProfileSummary,
    ClusterDynamics,
    ClusterState,
    CompassQuadrant,
    DecayLambdas,
    FactorBreakdown,
    FactorContributions,
    PopulationMetrics,
    QuadrantMetrics,
    RentEstimate,
    ScoringResult,
    ScoringWeights,
    SubScores,
)
from app.services.worldpop_service import estimate_catchment_population

DEFAULT_WEIGHTS = ScoringWeights()
QUADRANT_ORDER: Tuple[CompassQuadrant, ...] = ("NE", "NW", "SE", "SW")

TRANSIT_ANCHOR_VALUES = {
    "station",
    "subway_entrance",
    "bus_station",
    "halt",
    "tram_stop",
    "platform",
}

CATEGORY_PROFILES: Dict[BusinessCategory, Dict[str, Any]] = {
    "cafe_fnb": {
        "category": "cafe_fnb",
        "label": "Cafes & F&B",
        "default_mode": "walk_in",
        "default_weights": {
            "demand": 0.35,
            "competition": 0.25,
            "synergy": 0.22,
            "accessibility": 0.18,
        },
        "decay_lambdas": {
            "demand": 2.2,
            "competition": 2.6,
            "synergy": 1.8,
        },
        "anchor_multipliers": {
            "mall": 1.6,
            "station": 1.6,
            "subway_entrance": 1.6,
            "university": 1.5,
            "department_store": 1.5,
            "marketplace": 1.4,
            "college": 1.35,
            "commercial": 1.3,
            "coworking": 1.35,
            "it": 1.3,
            "company": 1.2,
            "hospital": 1.2,
            "clinic": 1.1,
            "office": 1.2,
            "bus_station": 1.1,
            "platform": 1.1,
            "_default": 0.9,
        },
        "agglomeration": {
            "sweet_spot_min": 3,
            "sweet_spot_max": 14,
            "max_demand_lift": 12.0,
            "cannibalization_radius_m": 200.0,
            "cannibalization_per_poi": 10.0,
            "max_cannibalization_penalty": 30.0,
        },
        "rent_tier_factor": 1.05,
        "population_demand_share": 0.20,
    },
    "cloud_kitchen": {
        "category": "cloud_kitchen",
        "label": "Cloud Kitchen",
        "default_mode": "delivery",
        "default_weights": {
            "demand": 0.42,
            "competition": 0.33,
            "synergy": 0.15,
            "accessibility": 0.10,
        },
        "decay_lambdas": {
            "demand": 0.9,
            "competition": 1.1,
            "synergy": 1.0,
        },
        "anchor_multipliers": {
            "apartments": 1.6,
            "residential": 1.55,
            "dormitory": 1.55,
            "university": 1.5,
            "hospital": 1.45,
            "it": 1.45,
            "college": 1.4,
            "coworking": 1.4,
            "office": 1.4,
            "company": 1.35,
            "commercial": 1.25,
            "mall": 0.85,
            "station": 0.8,
            "subway_entrance": 0.8,
            "bus_station": 0.8,
            "_default": 0.9,
        },
        "agglomeration": {
            "sweet_spot_min": 2,
            "sweet_spot_max": 8,
            "max_demand_lift": 0.0,
            "cannibalization_radius_m": 120.0,
            "cannibalization_per_poi": 5.0,
            "max_cannibalization_penalty": 15.0,
        },
        "rent_tier_factor": 0.62,
        "population_demand_share": 0.55,
    },
    "retail": {
        "category": "retail",
        "label": "Retail",
        "default_mode": "walk_in",
        "default_weights": {
            "demand": 0.34,
            "competition": 0.24,
            "synergy": 0.24,
            "accessibility": 0.18,
        },
        "decay_lambdas": {
            "demand": 2.0,
            "competition": 2.3,
            "synergy": 1.8,
        },
        "anchor_multipliers": {
            "mall": 1.7,
            "department_store": 1.6,
            "marketplace": 1.6,
            "station": 1.5,
            "subway_entrance": 1.5,
            "commercial": 1.4,
            "bus_station": 1.2,
            "university": 1.2,
            "hospital": 1.1,
            "office": 1.1,
            "_default": 0.95,
        },
        "agglomeration": {
            "sweet_spot_min": 4,
            "sweet_spot_max": 18,
            "max_demand_lift": 10.0,
            "cannibalization_radius_m": 180.0,
            "cannibalization_per_poi": 8.0,
            "max_cannibalization_penalty": 24.0,
        },
        "rent_tier_factor": 1.12,
        "population_demand_share": 0.25,
    },
    "tech_coworking": {
        "category": "tech_coworking",
        "label": "Tech & Coworking",
        "default_mode": "walk_in",
        "default_weights": {
            "demand": 0.38,
            "competition": 0.22,
            "synergy": 0.18,
            "accessibility": 0.22,
        },
        "decay_lambdas": {
            "demand": 1.8,
            "competition": 2.1,
            "synergy": 1.9,
        },
        "anchor_multipliers": {
            "it": 1.65,
            "station": 1.6,
            "subway_entrance": 1.6,
            "coworking": 1.5,
            "company": 1.4,
            "commercial": 1.4,
            "university": 1.35,
            "office": 1.3,
            "college": 1.25,
            "mall": 1.1,
            "bus_station": 1.1,
            "_default": 0.9,
        },
        "agglomeration": {
            "sweet_spot_min": 2,
            "sweet_spot_max": 9,
            "max_demand_lift": 6.0,
            "cannibalization_radius_m": 220.0,
            "cannibalization_per_poi": 9.0,
            "max_cannibalization_penalty": 27.0,
        },
        "rent_tier_factor": 0.90,
        "population_demand_share": 0.15,
    },
    "health_wellness": {
        "category": "health_wellness",
        "label": "Health & Wellness",
        "default_mode": "walk_in",
        "default_weights": {
            "demand": 0.34,
            "competition": 0.28,
            "synergy": 0.22,
            "accessibility": 0.16,
        },
        "decay_lambdas": {
            "demand": 1.9,
            "competition": 2.4,
            "synergy": 1.7,
        },
        "anchor_multipliers": {
            "hospital": 1.6,
            "clinic": 1.45,
            "apartments": 1.45,
            "residential": 1.4,
            "it": 1.4,
            "office": 1.35,
            "mall": 1.3,
            "station": 1.3,
            "subway_entrance": 1.3,
            "university": 1.25,
            "_default": 0.95,
        },
        "agglomeration": {
            "sweet_spot_min": 2,
            "sweet_spot_max": 10,
            "max_demand_lift": 5.0,
            "cannibalization_radius_m": 200.0,
            "cannibalization_per_poi": 9.0,
            "max_cannibalization_penalty": 27.0,
        },
        "rent_tier_factor": 0.96,
        "population_demand_share": 0.35,
    },
    "quick_commerce": {
        "category": "quick_commerce",
        "label": "Quick Commerce",
        "default_mode": "delivery",
        "default_weights": {
            "demand": 0.44,
            "competition": 0.30,
            "synergy": 0.14,
            "accessibility": 0.12,
        },
        "decay_lambdas": {
            "demand": 1.0,
            "competition": 1.3,
            "synergy": 1.1,
        },
        "anchor_multipliers": {
            "apartments": 1.65,
            "residential": 1.6,
            "dormitory": 1.5,
            "it": 1.4,
            "office": 1.35,
            "university": 1.35,
            "hospital": 1.3,
            "marketplace": 1.2,
            "mall": 0.9,
            "_default": 0.9,
        },
        "agglomeration": {
            "sweet_spot_min": 2,
            "sweet_spot_max": 7,
            "max_demand_lift": 2.0,
            "cannibalization_radius_m": 140.0,
            "cannibalization_per_poi": 6.0,
            "max_cannibalization_penalty": 18.0,
        },
        "rent_tier_factor": 0.68,
        "population_demand_share": 0.55,
    },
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


def get_category_profile(business_category: str) -> Dict[str, Any]:
    """Return profile definition for a supported BusinessCategory."""
    profile = CATEGORY_PROFILES.get(business_category)  # type: ignore[arg-type]
    if profile is None:
        raise ValueError(f"Unsupported business_category: {business_category}")
    return profile


def get_category_profile_details() -> Dict[BusinessCategory, CategoryProfileDetail]:
    """Return serializable CategoryProfileDetail mapping for all supported categories."""
    details: Dict[BusinessCategory, CategoryProfileDetail] = {}
    for cat_key, profile in CATEGORY_PROFILES.items():
        details[cat_key] = CategoryProfileDetail(
            category=cat_key,
            label=profile["label"],
            default_mode=profile["default_mode"],
            decay_lambdas=DecayLambdas(**profile["decay_lambdas"]),
            default_weights=ScoringWeights(**profile["default_weights"]),
            agglomeration=AgglomerationConfig(**profile["agglomeration"]),
            rent_tier_factor=float(profile["rent_tier_factor"]),
            population_demand_share=float(profile["population_demand_share"]),
        )
    return details


def compute_population_score(density_per_sqkm: int) -> float:
    """Map WorldPop residential density (people/km^2) to an asymptotic 0-100 score."""
    return round(100.0 * (1.0 - math.exp(-max(0, int(density_per_sqkm)) / 14000.0)), 2)


def decay_weight(distance_m: float, radius_m: int, decay_lambda: float) -> float:
    """Compute exponential distance-decay weight: exp(-lambda * (d / radius_m))."""
    ratio = max(0.0, float(distance_m)) / max(float(radius_m), 1.0)
    return math.exp(-decay_lambda * ratio)


def get_anchor_tier_multiplier(
    osm_type: str,
    business_category: str = "cafe_fnb",
) -> float:
    """Return category-calibrated demand multiplier for a demand_anchor OSM tag."""
    profile = CATEGORY_PROFILES.get(business_category, CATEGORY_PROFILES["cafe_fnb"])  # type: ignore[index]
    multipliers: Dict[str, float] = profile["anchor_multipliers"]

    parts = osm_type.split(":", 1)
    key = parts[0]
    val = parts[1] if len(parts) > 1 else ""

    if val in multipliers:
        return multipliers[val]
    if key in multipliers:
        return multipliers[key]
    return multipliers.get("_default", 0.9)


def normalize_weights(
    weights: Optional[ScoringWeights],
    default_weights: Optional[ScoringWeights] = None,
) -> ScoringWeights:
    """Normalize factor weights so their sum equals 1.0."""
    fallback = default_weights or DEFAULT_WEIGHTS
    raw = weights or fallback
    total = raw.demand + raw.competition + raw.synergy + raw.accessibility
    if total <= 0.0:
        return fallback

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
    business_category: str = "cafe_fnb",
) -> Tuple[Dict[CompassQuadrant, QuadrantMetrics], CompassQuadrant, str]:
    """Partition all POIs into NE/NW/SE/SW quadrants and identify strongest demand gap."""
    profile = get_category_profile(business_category)
    lambdas = profile["decay_lambdas"]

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
        acc[q]["comp_mass"] += decay_weight(
            float(poi["distance_m"]),
            radius_m,
            lambdas["competition"],
        )

    for poi in pois.get("demand_anchors", []):
        q = _classify_quadrant(origin_lat, origin_lng, float(poi["lat"]), float(poi["lng"]))
        acc[q]["demand_anchors"] += 1
        tier = get_anchor_tier_multiplier(str(poi.get("osm_type", "")), business_category)
        acc[q]["anchor_mass"] += tier * decay_weight(
            float(poi["distance_m"]),
            radius_m,
            lambdas["demand"],
        )

    for poi in pois.get("complementary", []):
        q = _classify_quadrant(origin_lat, origin_lng, float(poi["lat"]), float(poi["lng"]))
        acc[q]["complementary"] += 1
        acc[q]["syn_mass"] += decay_weight(
            float(poi["distance_m"]),
            radius_m,
            lambdas["synergy"],
        )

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


def _format_rent_number(value: float) -> str:
    """Render rent figures without trailing .0 for readable ₹ citations."""
    numeric = float(value)
    if numeric.is_integer():
        return str(int(numeric))
    return f"{numeric:g}"


def estimate_indian_rent_inr(
    city_name: Optional[str],
    total_pois: int,
    demand_pull: float,
    rent_tier_factor: float = 1.0,
    user_rent_inr_sqft: Optional[float] = None,
) -> RentEstimate:
    """Estimate commercial lease range or apply an explicit user-quoted rent override."""
    normalized_city = (city_name or "").strip().lower()
    base_mid, city_tier = INDIAN_CITY_RENT_BENCHMARKS.get(
        normalized_city,
        (75, "Indian Urban Baseline"),
    )

    if total_pois < 4:
        density_factor = 0.92
    else:
        density_factor = 1.0 + min(0.32, 0.012 * total_pois + 0.001 * demand_pull)

    mid = max(28, int(round(base_mid * density_factor * rent_tier_factor)))
    min_rent = max(22, int(round(mid * 0.8)))
    max_rent = max(min_rent + 6, int(round(mid * 1.25)))

    if user_rent_inr_sqft is not None:
        quoted = float(user_rent_inr_sqft)
        delta_pct = round(((quoted - float(mid)) / float(mid)) * 100.0, 1)
        return RentEstimate(
            min=min_rent,
            mid=mid,
            max=max_rent,
            currency="INR",
            unit="₹/sq.ft/mo",
            city_tier=city_tier,
            is_model_estimate=False,
            source="user_quoted",
            user_quoted_inr_sqft=quoted,
            effective_rent_inr_sqft=quoted,
            delta_vs_estimate_pct=delta_pct,
            disclaimer=(
                f"Using your quoted rent (₹{_format_rent_number(quoted)}/sq.ft/mo) "
                f"vs. ₹{mid}/sq.ft/mo model estimate."
            ),
        )

    return RentEstimate(
        min=min_rent,
        mid=mid,
        max=max_rent,
        currency="INR",
        unit="₹/sq.ft/mo",
        city_tier=city_tier,
        is_model_estimate=True,
        source="model_estimate",
        user_quoted_inr_sqft=None,
        effective_rent_inr_sqft=float(mid),
        delta_vs_estimate_pct=None,
        disclaimer="Model estimate only — enter your actual quoted rent for accurate ROI.",
    )


def _evaluate_cluster_dynamics(
    *,
    competitor_count: int,
    profile: Dict[str, Any],
    cannibalization_penalty: float,
) -> Tuple[ClusterState, float, float, str]:
    """Evaluate destination clustering lift vs. competition saturation for a category."""
    agg = profile["agglomeration"]
    sweet_min = int(agg["sweet_spot_min"])
    sweet_max = int(agg["sweet_spot_max"])
    max_lift = float(agg["max_demand_lift"])
    mode = profile["default_mode"]
    label = profile["label"]

    if competitor_count <= 1:
        cluster_state: ClusterState = "underserved"
    elif competitor_count < sweet_min:
        cluster_state = "emerging_cluster"
    elif competitor_count <= sweet_max:
        cluster_state = "optimal_hub"
    else:
        cluster_state = "oversaturated"

    agglomeration_bonus = 0.0
    comp_mass_multiplier = 1.0

    if max_lift > 0.0:
        if cluster_state == "emerging_cluster":
            agglomeration_bonus = round(max_lift * 0.35, 2)
            comp_mass_multiplier = 0.88
        elif cluster_state == "optimal_hub":
            span = max(1, sweet_max - sweet_min)
            pos = (competitor_count - sweet_min) / span
            # Concave peak inside the active cluster sweet spot
            bell = max(0.65, min(1.0, 1.0 - abs(pos - 0.5) / 0.85))
            agglomeration_bonus = round(max_lift * bell, 2)
            comp_mass_multiplier = 0.78
        elif cluster_state == "oversaturated":
            overshoot = competitor_count - sweet_max
            fade = max(0.0, 1.0 - overshoot / max(4.0, float(sweet_max)))
            agglomeration_bonus = round(max_lift * 0.35 * fade, 2)
            comp_mass_multiplier = 1.15
    else:
        if cluster_state == "oversaturated":
            comp_mass_multiplier = 1.15

    if mode == "delivery":
        if cluster_state == "oversaturated":
            explanation = (
                f"Delivery corridor is saturated ({competitor_count} competing outlets vs. "
                f"{sweet_min}-{sweet_max} sweet spot) with no walk-in spillover lift "
                f"(+{agglomeration_bonus:.1f} pts)."
            )
        else:
            explanation = (
                f"Delivery-first {label} format receives negligible walk-in spillover "
                f"(+{agglomeration_bonus:.1f} pts) across {competitor_count} local peers; "
                f"app-delivery competition drives headroom."
            )
    else:
        if cluster_state == "underserved":
            explanation = (
                f"Minimal direct competition ({competitor_count} peer) leaves headroom open "
                f"but generates no destination cluster lift yet."
            )
        elif cluster_state == "emerging_cluster":
            explanation = (
                f"Early {competitor_count}-peer cluster builds +{agglomeration_bonus:.1f} pts "
                f"of emerging footfall pull before sweet-spot density ({sweet_min}-{sweet_max})."
            )
        elif cluster_state == "optimal_hub":
            explanation = (
                f"Active {competitor_count}-peer destination hub adds +{agglomeration_bonus:.1f} pts "
                f"of agglomeration lift and softens head-to-head pressure."
            )
        else:
            explanation = (
                f"Oversaturated corridor ({competitor_count} peers vs. {sweet_min}-{sweet_max} "
                f"sweet spot) erodes cluster lift (+{agglomeration_bonus:.1f} pts) and "
                f"compresses headroom."
            )

    _ = cannibalization_penalty  # Carried on ClusterDynamics for UI transparency
    return cluster_state, agglomeration_bonus, comp_mass_multiplier, explanation


def score_site(
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
    pois: Dict[str, List[Dict[str, Any]]],
    city_name: Optional[str] = None,
    weights: Optional[ScoringWeights] = None,
    service_mode: str = "walk_in",
    effective_radius_m: Optional[int] = None,
    population: Optional[PopulationMetrics] = None,
    area_sqkm: Optional[float] = None,
    polygon: Optional[Dict[str, Any]] = None,
    user_rent_inr_sqft: Optional[float] = None,
) -> ScoringResult:
    """Compute category-aware LVI score, WorldPop demand blend, clustering, and rent."""
    profile = get_category_profile(business_category)
    lambdas = profile["decay_lambdas"]
    agg = profile["agglomeration"]
    default_cat_weights = ScoringWeights(**profile["default_weights"])
    effective_mode = service_mode if service_mode in ("walk_in", "delivery") else "walk_in"
    decay_radius_m = max(1, int(effective_radius_m or radius_m))
    resolved_area_sqkm = (
        float(area_sqkm)
        if area_sqkm is not None
        else round(math.pi * (decay_radius_m / 1000.0) ** 2, 2)
    )

    if population is not None:
        pop_metrics = population
    else:
        pop_dict = estimate_catchment_population(
            lat=lat,
            lng=lng,
            radius_m=decay_radius_m,
            area_sqkm=resolved_area_sqkm,
            polygon=polygon,
            city_name=city_name,
        )
        pop_metrics = PopulationMetrics(**pop_dict)

    competitors = pois.get("competitors", [])
    demand_anchors = pois.get("demand_anchors", [])
    complementary = pois.get("complementary", [])
    total_pois = len(competitors) + len(demand_anchors) + len(complementary)

    # 1. Demand Pull (0-100): category blend of OSM commercial anchors & WorldPop density + clustering lift
    weighted_anchor_mass = sum(
        get_anchor_tier_multiplier(str(p.get("osm_type", "")), business_category)
        * decay_weight(float(p["distance_m"]), decay_radius_m, decay_lambda=lambdas["demand"])
        for p in demand_anchors
    )
    poi_demand_score = 100.0 * (1.0 - math.exp(-0.28 * weighted_anchor_mass))
    pop_demand_score = compute_population_score(pop_metrics.density_per_sqkm)
    pop_share = float(profile["population_demand_share"])
    blended_demand_pull = (1.0 - pop_share) * poi_demand_score + pop_share * pop_demand_score

    cann_radius = float(agg["cannibalization_radius_m"])
    cann_step = float(agg["cannibalization_per_poi"])
    cann_max = float(agg["max_cannibalization_penalty"])
    close_competitors = sum(
        1 for p in competitors if float(p["distance_m"]) <= cann_radius
    )
    cannibalization_penalty = round(
        min(cann_max, close_competitors * cann_step),
        2,
    )

    (
        cluster_state,
        agglomeration_bonus,
        comp_mass_multiplier,
        cluster_explanation,
    ) = _evaluate_cluster_dynamics(
        competitor_count=len(competitors),
        profile=profile,
        cannibalization_penalty=cannibalization_penalty,
    )
    mode_suffix = (
        f" Evaluated over a {decay_radius_m}m eq. rider delivery isochrone."
        if effective_mode == "delivery"
        else f" Evaluated over a {decay_radius_m}m walk-in street radius."
    )
    cluster_explanation = f"{cluster_explanation}{mode_suffix}"

    demand_pull = round(min(100.0, blended_demand_pull + agglomeration_bonus), 2)

    # 2. Competitive Headroom (0-100) with cluster moderation & hyper-local penalty
    weighted_competitor_mass = sum(
        decay_weight(float(p["distance_m"]), decay_radius_m, decay_lambda=lambdas["competition"])
        for p in competitors
    )
    effective_comp_mass = weighted_competitor_mass * comp_mass_multiplier
    base_headroom = 100.0 * math.exp(-0.14 * effective_comp_mass)
    competitive_headroom = round(
        max(0.0, min(100.0, base_headroom - cannibalization_penalty)),
        2,
    )

    # 3. Ecosystem Synergy (0-100)
    weighted_synergy_mass = sum(
        decay_weight(float(p["distance_m"]), decay_radius_m, decay_lambda=lambdas["synergy"])
        for p in complementary
    )
    ecosystem_synergy = round(100.0 * (1.0 - math.exp(-0.25 * weighted_synergy_mass)), 2)

    # 4. Accessibility (0-100): walk-in proximity vs delivery polygon order-density reach
    if demand_anchors:
        nearest_anchor = min(demand_anchors, key=lambda p: float(p["distance_m"]))
        nearest_dist = float(nearest_anchor["distance_m"])
        proximity_score = 100.0 * math.exp(
            -lambdas["demand"] * 0.8 * (nearest_dist / float(decay_radius_m))
        )
        nearest_val = str(nearest_anchor.get("osm_type", "")).split(":", 1)[-1]
        if nearest_val in TRANSIT_ANCHOR_VALUES and effective_mode == "walk_in":
            proximity_score = min(100.0, proximity_score * 1.1)
    else:
        proximity_score = 0.0

    balance_score = 100.0 * (
        (weighted_anchor_mass + 0.5)
        / (weighted_anchor_mass + weighted_competitor_mass + 1.0)
    )
    if effective_mode == "delivery":
        catchment_density = 100.0 * (1.0 - math.exp(-0.22 * len(demand_anchors)))
        coverage_score = 0.5 * balance_score + 0.5 * catchment_density
        accessibility = round(
            max(0.0, min(100.0, 0.35 * proximity_score + 0.65 * coverage_score)),
            2,
        )
    else:
        accessibility = round(
            max(0.0, min(100.0, 0.65 * proximity_score + 0.35 * balance_score)),
            2,
        )

    norm_w = normalize_weights(weights, default_weights=default_cat_weights)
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
    if len(demand_anchors) < 2 or poi_demand_score < 35.0:
        risk_flags.append("LOW_ANCHOR_DENSITY")
    if cluster_state == "oversaturated" or competitive_headroom < 45.0:
        risk_flags.append("SATURATED_CATCHMENT")
    if total_pois < 5:
        risk_flags.append("SPARSE_OSM_DATA")

    quadrants, best_direction, rationale = compute_quadrant_analysis(
        origin_lat=lat,
        origin_lng=lng,
        radius_m=decay_radius_m,
        pois=pois,
        business_category=business_category,
    )
    rent_estimate = estimate_indian_rent_inr(
        city_name=city_name,
        total_pois=total_pois,
        demand_pull=demand_pull,
        rent_tier_factor=float(profile["rent_tier_factor"]),
        user_rent_inr_sqft=user_rent_inr_sqft,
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
        category_profile=CategoryProfileSummary(
            category=profile["category"],
            label=profile["label"],
            default_mode=profile["default_mode"],
            decay_lambdas=DecayLambdas(**lambdas),
            default_weights=default_cat_weights,
        ),
        cluster_dynamics=ClusterDynamics(
            cluster_state=cluster_state,
            competitor_count=len(competitors),
            agglomeration_bonus=agglomeration_bonus,
            cannibalization_penalty=cannibalization_penalty,
            explanation=cluster_explanation,
        ),
        population=pop_metrics,
    )
