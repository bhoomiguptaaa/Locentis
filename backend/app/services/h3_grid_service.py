from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import h3

from app.db.h3_store import upsert_hex_scores
from app.db.postgis_store import (
    OSM_TAG_COLUMNS,
    fetch_city_osm_pois,
    fetch_city_worldpop_cells,
    has_ingested_city,
    is_postgis_enabled,
)
from app.models.discovery_schemas import HexScoreRecord, PrecomputeCitySummary
from app.models.schemas import BusinessCategory, PopulationMetrics, ScoringResult
from app.services.economics_service import CATEGORY_ECONOMICS_DEFAULTS
from app.services.isochrone_service import (
    build_fallback_isochrone,
    compute_polygon_area_sqkm,
    point_in_geojson_polygon,
)
from app.services.overpass_service import (
    classify_osm_tags,
    haversine_distance_m,
    resolve_poi_name,
)
from app.services.pilot_cities import PILOT_CITIES, is_point_in_bbox
from app.services.scoring_service import (
    CATEGORY_PROFILES,
    INDIAN_CITY_RENT_BENCHMARKS,
    score_site,
)
from app.services.worldpop_service import (
    _aggregate_cells_locally,
    _build_metrics_from_aggregate,
    _load_pilot_snapshot_cells,
    estimate_catchment_population,
)

DEFAULT_H3_RESOLUTION = 8
DEFAULT_WALK_IN_RADIUS_M = 1000
DEFAULT_DELIVERY_TRAVEL_MIN = 15

ALL_BUSINESS_CATEGORIES: Tuple[BusinessCategory, ...] = (
    "cafe_fnb",
    "cloud_kitchen",
    "retail",
    "tech_coworking",
    "health_wellness",
    "quick_commerce",
)

PILOT_SNAPSHOT_DIR = Path(__file__).resolve().parents[2] / "data" / "pilot_snapshots"

LOCALITY_ANCHORS: Dict[str, Tuple[Tuple[str, float, float], ...]] = {
    "lucknow": (
        ("Hazratganj", 26.8467, 80.9462),
        ("Gomti Nagar • Vibhuti Khand", 26.8689, 81.0024),
        ("Gomti Nagar • Patrakarpuram", 26.8548, 80.9960),
        ("Aliganj Sector H", 26.8908, 80.9452),
        ("Indira Nagar • Munshipulia", 26.8865, 80.9985),
        ("Mahanagar", 26.8755, 80.9545),
        ("Charbagh", 26.8325, 80.9225),
        ("Aminabad", 26.8475, 80.9255),
        ("Chowk", 26.8635, 80.9085),
        ("Rajajipuram", 26.8425, 80.8840),
        ("Jankipuram", 26.9125, 80.9495),
        ("Ashiyana", 26.7935, 80.9165),
        ("Shaheed Path / Palassio", 26.8095, 81.0095),
    ),
    "jaipur": (
        ("C-Scheme", 26.9068, 75.7995),
        ("MI Road", 26.9154, 75.8130),
        ("Malviya Nagar", 26.8549, 75.8143),
        ("Vaishali Nagar", 26.9114, 75.7435),
        ("Mansarovar", 26.8682, 75.7647),
        ("Raja Park", 26.8975, 75.8295),
        ("Tonk Road / Bapu Nagar", 26.8815, 75.8025),
        ("Johari Bazar / Pink City", 26.9215, 75.8265),
        ("Vidyadhar Nagar", 26.9585, 75.7825),
        ("Jagatpura", 26.8355, 75.8395),
        ("Bani Park", 26.9275, 75.7905),
        ("Civil Lines", 26.9095, 75.7810),
    ),
}

_BEARING_NAMES: Tuple[str, ...] = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def _validate_city_slug(city_slug: str) -> str:
    slug = city_slug.strip().lower()
    if slug not in PILOT_CITIES:
        supported = ", ".join(sorted(PILOT_CITIES.keys()))
        raise ValueError(f"Unsupported pilot city '{city_slug}'. Expected one of: {supported}.")
    return slug


def _extract_poi_tags(raw_record: Dict[str, Any]) -> Dict[str, Any]:
    raw_tags = raw_record.get("tags_json")
    if raw_tags is None:
        raw_tags = raw_record.get("tags")
    if isinstance(raw_tags, str):
        raw_tags = json.loads(raw_tags)

    tags: Dict[str, Any] = dict(raw_tags) if isinstance(raw_tags, dict) else {}
    for col in OSM_TAG_COLUMNS:
        col_val = raw_record.get(col)
        if isinstance(col_val, str) and col_val.strip() and col not in tags:
            tags[col] = col_val.strip()
    return tags


def _load_city_source_data(
    city_slug: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Load city OSM POIs and WorldPop grid cells from PostGIS (if active & seeded) or snapshots."""
    slug = _validate_city_slug(city_slug)

    if is_postgis_enabled() and has_ingested_city(slug):
        raw_pois = fetch_city_osm_pois(slug)
        wp_cells = fetch_city_worldpop_cells(slug)
        if not wp_cells:
            wp_cells = _load_pilot_snapshot_cells(slug)
        return raw_pois, wp_cells

    snapshot_path = PILOT_SNAPSHOT_DIR / f"{slug}.json"
    raw_pois: List[Dict[str, Any]] = []
    if snapshot_path.exists():
        loaded = json.loads(snapshot_path.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            raw_pois = loaded

    wp_cells = _load_pilot_snapshot_cells(slug)
    return raw_pois, wp_cells


def _cardinal_bearing(
    anchor_lat: float,
    anchor_lng: float,
    target_lat: float,
    target_lng: float,
) -> str:
    d_lat = target_lat - anchor_lat
    d_lng = (target_lng - anchor_lng) * math.cos(math.radians(anchor_lat))
    angle_deg = (math.degrees(math.atan2(d_lng, d_lat)) + 360.0) % 360.0
    idx = int((angle_deg + 22.5) // 45.0) % 8
    return _BEARING_NAMES[idx]


def assign_locality_labels(
    city_slug: str,
    hex_centers: Sequence[Tuple[str, float, float]],
) -> Dict[str, str]:
    """Assign deterministic, unique, human-readable neighborhood labels to H3 hex centers."""
    slug = _validate_city_slug(city_slug)
    anchors = LOCALITY_ANCHORS.get(slug, ())
    if not anchors:
        return {hex_id: f"{PILOT_CITIES[slug]['name']} ({hex_id[-4:]})" for hex_id, _, _ in hex_centers}

    # First pass: compute nearest anchor, distance, and base candidate
    resolved: List[Tuple[str, str, float, str]] = []
    for hex_id, lat, lng in hex_centers:
        best_anchor = anchors[0]
        best_dist = float("inf")
        for anchor in anchors:
            dist = haversine_distance_m(anchor[1], anchor[2], lat, lng)
            if dist < best_dist:
                best_dist = dist
                best_anchor = anchor
        anchor_name, a_lat, a_lng = best_anchor
        bearing = _cardinal_bearing(a_lat, a_lng, lat, lng)
        resolved.append((hex_id, anchor_name, best_dist, bearing))

    # Group by anchor so only the single closest hex within 900m gets "<Area> Core"
    by_anchor: Dict[str, List[Tuple[str, float, str]]] = {}
    for hex_id, anchor_name, dist_m, bearing in resolved:
        by_anchor.setdefault(anchor_name, []).append((hex_id, dist_m, bearing))

    prelim_labels: Dict[str, Tuple[str, float]] = {}
    for anchor_name, entries in by_anchor.items():
        entries.sort(key=lambda item: (item[1], item[0]))
        core_claimed = False
        for hex_id, dist_m, bearing in entries:
            if dist_m <= 900.0 and not core_claimed:
                label = f"{anchor_name} Core"
                core_claimed = True
            elif dist_m <= 900.0:
                label = f"{anchor_name} ({bearing})"
            else:
                label = f"{bearing} of {anchor_name}"
            prelim_labels[hex_id] = (label, dist_m)

    # Deduplicate any identical directional labels cleanly (e.g. two NE hexes)
    by_label: Dict[str, List[Tuple[str, float]]] = {}
    for hex_id, (label, dist_m) in prelim_labels.items():
        by_label.setdefault(label, []).append((hex_id, dist_m))

    final_labels: Dict[str, str] = {}
    used_labels: Set[str] = set()
    for base_label, items in by_label.items():
        items.sort(key=lambda item: (item[1], item[0]))
        if len(items) == 1 and base_label not in used_labels:
            final_labels[items[0][0]] = base_label
            used_labels.add(base_label)
            continue

        for idx, (hex_id, dist_m) in enumerate(items, start=1):
            dist_km = round(dist_m / 1000.0, 1)
            candidate = (
                base_label
                if idx == 1 and base_label not in used_labels
                else f"{base_label} ({dist_km:.1f}km)"
            )
            if candidate in used_labels:
                candidate = f"{base_label} ({dist_km:.1f}km • {hex_id[-4:]})"
            used_labels.add(candidate)
            final_labels[hex_id] = candidate

    return final_labels


def generate_city_hex_ids(
    city_slug: str,
    resolution: int = DEFAULT_H3_RESOLUTION,
) -> List[str]:
    """Build deterministic H3 cell IDs covering WorldPop + OSM urban hubs inside city bbox."""
    slug = _validate_city_slug(city_slug)
    bbox = PILOT_CITIES[slug]["bbox"]
    raw_pois, wp_cells = _load_city_source_data(slug)

    seed_points: List[Tuple[float, float]] = []
    for cell in wp_cells:
        seed_points.append((float(cell["lat"]), float(cell["lng"])))
    for poi in raw_pois:
        seed_points.append((float(poi["lat"]), float(poi["lng"])))

    if not seed_points:
        c_lat, c_lng = PILOT_CITIES[slug]["center"]
        seed_points.append((float(c_lat), float(c_lng)))

    candidate_cells: Set[str] = set()
    for lat, lng in seed_points:
        origin_cell = h3.latlng_to_cell(lat, lng, resolution)
        for neighbor in h3.grid_disk(origin_cell, 1):
            candidate_cells.add(str(neighbor))

    filtered_cells: List[str] = []
    for hex_id in sorted(candidate_cells):
        c_lat, c_lng = h3.cell_to_latlng(hex_id)
        if is_point_in_bbox(float(c_lat), float(c_lng), bbox):
            filtered_cells.append(hex_id)

    return filtered_cells


def hex_to_geojson_polygon(hex_id: str) -> Dict[str, Any]:
    """Convert an H3 cell index into a closed [lng, lat] GeoJSON Polygon."""
    boundary_lat_lng = h3.cell_to_boundary(hex_id)
    ring: List[List[float]] = [
        [round(float(lng), 6), round(float(lat), 6)]
        for lat, lng in boundary_lat_lng
    ]
    if ring and ring[0] != ring[-1]:
        ring.append(list(ring[0]))
    return {"type": "Polygon", "coordinates": [ring]}


def get_hex_area_sqkm(hex_id: str) -> float:
    """Return physical surface area in sq.km for a single H3 cell."""
    return round(float(h3.cell_area(hex_id, unit="km^2")), 4)


def build_hex_reasons_and_risks(
    scoring_result: ScoringResult,
    counts: Dict[str, int],
    rent_mid: float,
    locality_label: str,
    service_mode: str,
    city_benchmark_mid: float = 65.0,
) -> Tuple[List[str], List[str]]:
    """Synthesize concise numeric positive drivers (2-4) and risk factors (1-3) per hex."""
    sub = scoring_result.factor_breakdown.sub_scores
    bd = scoring_result.factor_breakdown
    pop = scoring_result.population
    cluster = scoring_result.cluster_dynamics
    total_pois = int(counts.get("total", 0))
    anchors = int(counts.get("demand_anchors", 0))
    competitors = int(counts.get("competitors", 0))
    complementary = int(counts.get("complementary", 0))
    mode_label = "delivery catchment" if service_mode == "delivery" else "walk-in radius"

    reasons: List[str] = []
    if sub.demand_pull >= 65.0 or anchors >= 3:
        reasons.append(
            f"Strong demand pull ({sub.demand_pull:.1f}/100) driven by {anchors} "
            f"demand anchors in the {locality_label} {mode_label}."
        )
    else:
        reasons.append(
            f"Baseline {mode_label} demand in {locality_label} scores {sub.demand_pull:.1f}/100 "
            f"across {anchors} demand anchors."
        )

    tier_text = pop.density_tier.replace("_", " ")
    reasons.append(
        f"WorldPop {tier_text} residential base (~{pop.density_per_sqkm:,}/km², "
        f"~{pop.estimated_population:,} residents in catchment)."
    )

    if cluster.agglomeration_bonus >= 3.0:
        reasons.append(
            f"{cluster.cluster_state.replace('_', ' ').title()} hub adds "
            f"+{cluster.agglomeration_bonus:.1f} pts of peer destination lift ({competitors} outlets)."
        )
    elif sub.competitive_headroom >= 65.0:
        reasons.append(
            f"High competitive headroom ({sub.competitive_headroom:.1f}/100) with "
            f"{competitors} competing outlets in range."
        )
    elif sub.ecosystem_synergy >= 50.0:
        reasons.append(
            f"Cross-footfall synergy scores {sub.ecosystem_synergy:.1f}/100 across "
            f"{complementary} complementary venues."
        )

    if rent_mid <= city_benchmark_mid * 1.05:
        reasons.append(
            f"Cost-efficient benchmark rent (~₹{int(round(rent_mid))}/sq.ft/mo vs. "
            f"₹{int(round(city_benchmark_mid))}/sq.ft city baseline)."
        )
    elif len(reasons) < 3:
        reasons.append(
            f"{'Delivery reach' if service_mode == 'delivery' else 'Transit & street access'} "
            f"sub-score sits at {sub.accessibility:.1f}/100."
        )

    risks: List[str] = []
    flags = set(scoring_result.risk_flags)
    if "HYPER_LOCAL_CANNIBALIZATION" in flags:
        risks.append(
            f"Hyper-local cannibalization: {bd.cannibalization_count} direct rival(s) inside "
            f"immediate walk radius (-{bd.cannibalization_penalty:.1f} pts)."
        )
    if "SATURATED_CATCHMENT" in flags:
        risks.append(
            f"Saturated {mode_label} ({competitors} rivals; competitive headroom "
            f"{sub.competitive_headroom:.1f}/100)."
        )
    if "LOW_ANCHOR_DENSITY" in flags:
        risks.append(
            f"Low commercial anchor pull ({anchors} anchors; demand sub-score "
            f"{sub.demand_pull:.1f}/100)."
        )
    if "SPARSE_OSM_DATA" in flags:
        risks.append(
            f"Sparse OSM mapping ({total_pois} categorized POIs) — field street survey advised."
        )

    if rent_mid > city_benchmark_mid * 1.12 and len(risks) < 3:
        premium_pct = round(((rent_mid / max(1.0, city_benchmark_mid)) - 1.0) * 100.0, 1)
        risks.append(
            f"Above-median benchmark rent (~₹{int(round(rent_mid))}/sq.ft/mo, +{premium_pct}% "
            f"above ₹{int(round(city_benchmark_mid))} city baseline)."
        )

    if not risks:
        if sub.competitive_headroom < 80.0:
            risks.append(
                f"Moderate rivalry trims competitive headroom to {sub.competitive_headroom:.1f}/100 "
                f"({competitors} peers nearby)."
            )
        else:
            risks.append(
                f"Early-stage corridor ({competitors} rivals, {total_pois} total POIs) requires "
                f"ground-level visibility & lease audit."
            )

    return reasons[:4], risks[:3]


def _prepare_classified_pois_for_category(
    raw_pois: Sequence[Dict[str, Any]],
    business_category: str,
) -> List[Dict[str, Any]]:
    prepared: List[Dict[str, Any]] = []
    for raw in raw_pois:
        tags = _extract_poi_tags(raw)
        classified = classify_osm_tags(tags, business_category)
        if classified is None:
            continue
        bucket, osm_type = classified
        raw_name = raw.get("name")
        name = (
            raw_name.strip()
            if isinstance(raw_name, str) and raw_name.strip()
            else resolve_poi_name(tags, osm_type)
        )
        prepared.append(
            {
                "id": str(raw["osm_id"]),
                "name": name,
                "bucket": bucket,
                "osm_type": osm_type,
                "lat": round(float(raw["lat"]), 6),
                "lng": round(float(raw["lng"]), 6),
            }
        )
    return prepared


def _filter_classified_pois(
    prepared_pois: Sequence[Dict[str, Any]],
    *,
    origin_lat: float,
    origin_lng: float,
    radius_m: int,
    polygon: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, int]]:
    buckets: Dict[str, List[Dict[str, Any]]] = {
        "competitors": [],
        "demand_anchors": [],
        "complementary": [],
    }
    radius_f = float(radius_m)

    for poi in prepared_pois:
        p_lat = poi["lat"]
        p_lng = poi["lng"]
        if polygon is not None:
            if not point_in_geojson_polygon(p_lng, p_lat, polygon):
                continue
            dist_m = haversine_distance_m(origin_lat, origin_lng, p_lat, p_lng)
        else:
            dist_m = haversine_distance_m(origin_lat, origin_lng, p_lat, p_lng)
            if dist_m > radius_f:
                continue

        buckets[poi["bucket"]].append(
            {
                "id": poi["id"],
                "name": poi["name"],
                "bucket": poi["bucket"],
                "osm_type": poi["osm_type"],
                "lat": p_lat,
                "lng": p_lng,
                "distance_m": round(dist_m, 1),
            }
        )

    for items in buckets.values():
        items.sort(key=lambda item: (item["distance_m"], item["id"]))

    counts = {
        "competitors": len(buckets["competitors"]),
        "demand_anchors": len(buckets["demand_anchors"]),
        "complementary": len(buckets["complementary"]),
    }
    counts["total"] = counts["competitors"] + counts["demand_anchors"] + counts["complementary"]
    return buckets, counts


def _compute_hex_population(
    *,
    wp_cells: Sequence[Dict[str, Any]],
    lat: float,
    lng: float,
    radius_m: int,
    area_sqkm: float,
    polygon: Optional[Dict[str, Any]],
    city_name: str,
) -> PopulationMetrics:
    if wp_cells:
        agg = _aggregate_cells_locally(
            list(wp_cells),
            lat=lat,
            lng=lng,
            radius_m=radius_m,
            polygon=polygon,
        )
        if agg["cells_sampled"] > 0 and agg["sampled_area_sqkm"] > 0.0:
            pop_dict = _build_metrics_from_aggregate(
                total_population=agg["total_population"],
                sampled_area_sqkm=agg["sampled_area_sqkm"],
                cells_sampled=agg["cells_sampled"],
                area_sqkm=area_sqkm,
                source="worldpop-pilot-grid",
            )
            return PopulationMetrics(**pop_dict)

    fallback_dict = estimate_catchment_population(
        lat=lat,
        lng=lng,
        radius_m=radius_m,
        area_sqkm=area_sqkm,
        polygon=polygon,
        city_name=city_name,
    )
    return PopulationMetrics(**fallback_dict)


def precompute_city_grid(
    city_slug: str,
    categories: Optional[Iterable[str]] = None,
    resolution: int = DEFAULT_H3_RESOLUTION,
    db_path: Optional[Path] = None,
    service_mode: Optional[str] = None,
) -> PrecomputeCitySummary:
    """Tessellate a pilot city into H3 hexes, score every category, and persist results."""
    t0 = time.perf_counter()
    slug = _validate_city_slug(city_slug)
    city_meta = PILOT_CITIES[slug]
    city_name = str(city_meta["name"])
    city_benchmark_mid = float(INDIAN_CITY_RENT_BENCHMARKS.get(slug, (65, "Tier-2 Growth Hub"))[0])

    selected_categories: List[BusinessCategory] = []
    target_iterable = list(categories) if categories is not None else list(ALL_BUSINESS_CATEGORIES)
    for cat in target_iterable:
        if cat not in CATEGORY_PROFILES:
            raise ValueError(f"Unsupported business_category: {cat}")
        selected_categories.append(cat)  # type: ignore[arg-type]

    hex_ids = generate_city_hex_ids(slug, resolution=resolution)
    raw_pois, wp_cells = _load_city_source_data(slug)

    hex_geometry: List[Tuple[str, float, float, Dict[str, Any]]] = []
    for hex_id in hex_ids:
        c_lat, c_lng = h3.cell_to_latlng(hex_id)
        # Touch cell_area for consistent H3 geometry telemetry
        _ = get_hex_area_sqkm(hex_id)
        hex_geometry.append(
            (
                hex_id,
                round(float(c_lat), 6),
                round(float(c_lng), 6),
                hex_to_geojson_polygon(hex_id),
            )
        )

    labels_by_hex = assign_locality_labels(
        slug,
        [(h_id, c_lat, c_lng) for h_id, c_lat, c_lng, _ in hex_geometry],
    )

    computed_at = datetime.now(timezone.utc).isoformat()
    walk_in_area_sqkm = round(math.pi * (DEFAULT_WALK_IN_RADIUS_M / 1000.0) ** 2, 2)

    all_records: List[HexScoreRecord] = []
    for category in selected_categories:
        profile = CATEGORY_PROFILES[category]
        resolved_mode = (
            service_mode
            if service_mode in ("walk_in", "delivery")
            else str(profile["default_mode"])
        )
        econ_defaults = CATEGORY_ECONOMICS_DEFAULTS[category]
        default_area_sqft = int(econ_defaults["area_sqft"])
        default_capex_inr = float(econ_defaults["setup_capex_inr"])

        prepared_pois = _prepare_classified_pois_for_category(raw_pois, category)

        for hex_id, center_lat, center_lng, boundary_geojson in hex_geometry:
            if resolved_mode == "delivery":
                polygon = build_fallback_isochrone(
                    lat=center_lat,
                    lng=center_lng,
                    travel_time_min=DEFAULT_DELIVERY_TRAVEL_MIN,
                )
                area_sqkm = compute_polygon_area_sqkm(polygon)
                effective_radius_m = max(
                    400,
                    int(round(math.sqrt(max(0.01, area_sqkm) * 1_000_000.0 / math.pi))),
                )
                search_radius_m = effective_radius_m
            else:
                polygon = None
                area_sqkm = walk_in_area_sqkm
                effective_radius_m = DEFAULT_WALK_IN_RADIUS_M
                search_radius_m = DEFAULT_WALK_IN_RADIUS_M

            buckets, counts = _filter_classified_pois(
                prepared_pois,
                origin_lat=center_lat,
                origin_lng=center_lng,
                radius_m=search_radius_m,
                polygon=polygon,
            )

            pop_metrics = _compute_hex_population(
                wp_cells=wp_cells,
                lat=center_lat,
                lng=center_lng,
                radius_m=search_radius_m,
                area_sqkm=area_sqkm,
                polygon=polygon,
                city_name=city_name,
            )

            scoring = score_site(
                lat=center_lat,
                lng=center_lng,
                radius_m=search_radius_m,
                business_category=category,
                pois=buckets,
                city_name=city_name,
                service_mode=resolved_mode,
                effective_radius_m=effective_radius_m,
                population=pop_metrics,
                area_sqkm=area_sqkm,
                polygon=polygon,
            )

            locality_label = labels_by_hex[hex_id]
            rent_est = scoring.estimated_rent_inr_sqft
            reasons, risks = build_hex_reasons_and_risks(
                scoring_result=scoring,
                counts=counts,
                rent_mid=float(rent_est.mid),
                locality_label=locality_label,
                service_mode=resolved_mode,
                city_benchmark_mid=city_benchmark_mid,
            )

            sub = scoring.factor_breakdown.sub_scores
            all_records.append(
                HexScoreRecord(
                    hex_id=hex_id,
                    city_slug=slug,
                    business_category=category,
                    service_mode=resolved_mode,  # type: ignore[arg-type]
                    resolution=resolution,
                    center_lat=center_lat,
                    center_lng=center_lng,
                    boundary_geojson=boundary_geojson,
                    locality_label=locality_label,
                    viability_score=float(scoring.viability_score),
                    grade=scoring.grade,
                    confidence=scoring.confidence,
                    sub_scores={
                        "demand_pull": float(sub.demand_pull),
                        "competitive_headroom": float(sub.competitive_headroom),
                        "ecosystem_synergy": float(sub.ecosystem_synergy),
                        "accessibility": float(sub.accessibility),
                    },
                    estimated_rent_low=float(rent_est.min),
                    estimated_rent_mid=float(rent_est.mid),
                    estimated_rent_high=float(rent_est.max),
                    default_area_sqft=default_area_sqft,
                    estimated_monthly_rent_inr=round(float(rent_est.mid) * default_area_sqft, 2),
                    estimated_setup_capex_inr=default_capex_inr,
                    competitor_count=counts["competitors"],
                    anchor_count=counts["demand_anchors"],
                    complementary_count=counts["complementary"],
                    population_density_per_sqkm=int(pop_metrics.density_per_sqkm),
                    estimated_population=int(pop_metrics.estimated_population),
                    cluster_state=scoring.cluster_dynamics.cluster_state,
                    agglomeration_bonus=float(scoring.cluster_dynamics.agglomeration_bonus),
                    reasons=reasons,
                    risks=risks,
                    computed_at=computed_at,
                )
            )

    stored_count = upsert_hex_scores(all_records, db_path=db_path)
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return PrecomputeCitySummary(
        city_slug=slug,
        resolution=resolution,
        hex_count=len(hex_ids),
        categories_computed=list(selected_categories),
        total_records_stored=stored_count,
        duration_ms=duration_ms,
    )
