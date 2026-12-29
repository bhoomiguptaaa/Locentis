from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.db import h3_store, shortlist_store
from app.db.postgis_store import has_ingested_city, is_postgis_enabled
from app.models.discovery_schemas import (
    BudgetFit,
    DiscoveredArea,
    DiscoveryCoverageCity,
    DiscoveryCoverageResponse,
    DiscoverySearchRequest,
    DiscoverySearchResponse,
    HexGridFeatureCollection,
    HexScoreRecord,
    ShortlistHexRequest,
)
from app.models.schemas import (
    CatchmentInfo,
    LocationSummary,
    POIBuckets,
    POICounts,
    SavedSiteDetail,
    ServiceMode,
    SiteAnalyzeResponse,
    UnitEconomicsRequest,
)
from app.services.economics_service import simulate_unit_economics
from app.services.h3_grid_service import (
    DEFAULT_DELIVERY_TRAVEL_MIN,
    DEFAULT_H3_RESOLUTION,
    DEFAULT_WALK_IN_RADIUS_M,
    _compute_hex_population,
    _filter_classified_pois,
    _load_city_source_data,
    _prepare_classified_pois_for_category,
    precompute_city_grid,
)
from app.services.isochrone_service import (
    build_fallback_isochrone,
    compute_polygon_area_sqkm,
)
from app.services.pilot_cities import PILOT_CITIES
from app.services.scoring_service import CATEGORY_PROFILES, score_site

STRETCH_BUDGET_FACTOR = 1.15

_BUDGET_PRIORITY: Dict[BudgetFit, int] = {
    "within_budget": 0,
    "no_budget_set": 0,
    "stretch_budget": 1,
    "over_budget": 2,
}


def resolve_service_mode(
    business_category: str,
    service_mode: Optional[str] = None,
) -> ServiceMode:
    """Resolve explicit service_mode or category default ('walk_in' vs 'delivery')."""
    if service_mode is not None:
        return service_mode  # type: ignore[return-value]
    profile = CATEGORY_PROFILES.get(business_category)  # type: ignore[arg-type]
    if profile is None:
        raise ValueError(f"Unsupported business_category: {business_category}")
    return str(profile["default_mode"])  # type: ignore[return-value]


def ensure_hex_scores(
    city_slug: str,
    business_category: str,
    service_mode: str,
    db_path: Optional[Path] = None,
) -> Tuple[List[HexScoreRecord], bool]:
    """Return stored H3 scores, precomputing the city/category grid lazily if absent."""
    records = h3_store.query_hex_scores(
        city_slug=city_slug,
        business_category=business_category,
        service_mode=service_mode,
        db_path=db_path,
    )
    if records:
        return records, False

    precompute_city_grid(
        city_slug=city_slug,
        categories=[business_category],
        resolution=DEFAULT_H3_RESOLUTION,
        db_path=db_path,
        service_mode=service_mode,
    )
    fresh_records = h3_store.query_hex_scores(
        city_slug=city_slug,
        business_category=business_category,
        service_mode=service_mode,
        db_path=db_path,
    )
    return fresh_records, True


def classify_budget_fit(
    monthly_rent_inr: float,
    setup_capex_inr: float,
    max_monthly_rent_inr: Optional[float],
    max_setup_capex_inr: Optional[float],
) -> Tuple[BudgetFit, Optional[float]]:
    """Classify hex monthly rent + capex fit and compute % utilization of rent cap."""
    utilization_pct: Optional[float] = None
    if max_monthly_rent_inr is not None and max_monthly_rent_inr > 0.0:
        utilization_pct = round(
            (monthly_rent_inr / float(max_monthly_rent_inr)) * 100.0,
            1,
        )

    if max_monthly_rent_inr is None and max_setup_capex_inr is None:
        return "no_budget_set", None

    within_rent = (
        max_monthly_rent_inr is None
        or monthly_rent_inr <= float(max_monthly_rent_inr)
    )
    within_capex = (
        max_setup_capex_inr is None
        or setup_capex_inr <= float(max_setup_capex_inr)
    )
    if within_rent and within_capex:
        return "within_budget", utilization_pct

    stretch_rent = (
        max_monthly_rent_inr is None
        or monthly_rent_inr <= float(max_monthly_rent_inr) * STRETCH_BUDGET_FACTOR
    )
    stretch_capex = (
        max_setup_capex_inr is None
        or setup_capex_inr <= float(max_setup_capex_inr) * STRETCH_BUDGET_FACTOR
    )
    if stretch_rent and stretch_capex:
        return "stretch_budget", utilization_pct

    return "over_budget", utilization_pct


def _evaluate_and_rank_hexes(
    hex_records: List[HexScoreRecord],
    *,
    max_monthly_rent_inr: Optional[float],
    max_setup_capex_inr: Optional[float],
    area_sqft: Optional[int],
    min_viability_score: Optional[float],
    include_over_budget_fallback: bool,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int]:
    """Evaluate budget fit across all hexes and emit deterministic ranked candidates."""
    evaluated_all: List[Dict[str, Any]] = []
    within_budget_count = 0

    for hex_rec in hex_records:
        effective_area = int(area_sqft or hex_rec.default_area_sqft)
        effective_rent = round(float(hex_rec.estimated_rent_mid) * effective_area, 2)
        budget_fit, util_pct = classify_budget_fit(
            monthly_rent_inr=effective_rent,
            setup_capex_inr=float(hex_rec.estimated_setup_capex_inr),
            max_monthly_rent_inr=max_monthly_rent_inr,
            max_setup_capex_inr=max_setup_capex_inr,
        )
        if budget_fit == "within_budget":
            within_budget_count += 1

        evaluated_all.append(
            {
                "record": hex_rec,
                "effective_area_sqft": effective_area,
                "effective_monthly_rent_inr": effective_rent,
                "budget_fit": budget_fit,
                "rent_budget_utilization_pct": util_pct,
            }
        )

    candidates = [
        item
        for item in evaluated_all
        if min_viability_score is None
        or float(item["record"].viability_score) >= float(min_viability_score)
    ]

    if not include_over_budget_fallback:
        candidates = [
            item
            for item in candidates
            if item["budget_fit"] in ("within_budget", "no_budget_set")
        ]

    candidates.sort(
        key=lambda item: (
            _BUDGET_PRIORITY[item["budget_fit"]],
            -float(item["record"].viability_score),
            float(item["effective_monthly_rent_inr"]),
            str(item["record"].hex_id),
        )
    )

    return evaluated_all, candidates, within_budget_count


def _build_discovery_summary(
    *,
    city_name: str,
    resolved_mode: str,
    total_hexes_evaluated: int,
    hexes_within_budget: int,
    has_budget_cap: bool,
    top_areas: List[DiscoveredArea],
) -> str:
    if not top_areas:
        return (
            f"Evaluated {total_hexes_evaluated} {city_name} hexes ({resolved_mode}), "
            f"and 0 areas matched all active filters ({hexes_within_budget} within budget)."
        )

    lead = top_areas[0]
    if has_budget_cap:
        fit_label = lead.budget_fit.replace("_", " ")
        return (
            f"Evaluated {total_hexes_evaluated} {city_name} hexes ({resolved_mode}): "
            f"{hexes_within_budget} fit within budget. #{lead.rank} overall is "
            f"{lead.locality_label} (LVI {lead.viability_score:.1f}, {lead.grade}, "
            f"~₹{int(round(lead.effective_monthly_rent_inr)):,}/mo, {fit_label})."
        )

    return (
        f"Evaluated {total_hexes_evaluated} {city_name} hexes ({resolved_mode}). "
        f"#{lead.rank} overall is {lead.locality_label} (LVI {lead.viability_score:.1f}, "
        f"{lead.grade}, ~₹{int(round(lead.effective_monthly_rent_inr)):,}/mo)."
    )


def search_top_areas(
    req: DiscoverySearchRequest,
    db_path: Optional[Path] = None,
) -> DiscoverySearchResponse:
    """Rank top H3 micro-markets in a pilot city under budget and viability constraints."""
    resolved_mode = resolve_service_mode(req.business_category, req.service_mode)
    hex_records, auto_precomputed = ensure_hex_scores(
        city_slug=req.city_slug,
        business_category=req.business_category,
        service_mode=resolved_mode,
        db_path=db_path,
    )

    _, ranked_candidates, within_budget_count = _evaluate_and_rank_hexes(
        hex_records,
        max_monthly_rent_inr=req.max_monthly_rent_inr,
        max_setup_capex_inr=req.max_setup_capex_inr,
        area_sqft=req.area_sqft,
        min_viability_score=req.min_viability_score,
        include_over_budget_fallback=req.include_over_budget_fallback,
    )

    selected = ranked_candidates[: req.top_k]
    top_areas: List[DiscoveredArea] = []

    for rank_idx, item in enumerate(selected, start=1):
        hex_rec: HexScoreRecord = item["record"]
        effective_area = int(item["effective_area_sqft"])
        econ = simulate_unit_economics(
            UnitEconomicsRequest(
                business_category=hex_rec.business_category,
                rent_per_sqft_inr=float(hex_rec.estimated_rent_mid),
                area_sqft=effective_area,
                viability_score=float(hex_rec.viability_score),
                demand_pull=float(hex_rec.sub_scores.get("demand_pull", 0.0)),
                competitive_headroom=float(
                    hex_rec.sub_scores.get("competitive_headroom", 0.0)
                ),
            )
        )
        base_scenario = econ.scenarios["base"]
        payload = hex_rec.model_dump()
        payload.update(
            {
                "rank": rank_idx,
                "effective_area_sqft": effective_area,
                "effective_monthly_rent_inr": float(item["effective_monthly_rent_inr"]),
                "budget_fit": item["budget_fit"],
                "rent_budget_utilization_pct": item["rent_budget_utilization_pct"],
                "estimated_break_even_orders_day": float(
                    econ.break_even_orders_per_day
                ),
                "estimated_payback_months": base_scenario.payback_months,
                "financial_verdict": str(econ.financial_verdict),
            }
        )
        top_areas.append(DiscoveredArea(**payload))

    city_name = str(PILOT_CITIES[req.city_slug]["name"])
    has_budget_cap = (
        req.max_monthly_rent_inr is not None or req.max_setup_capex_inr is not None
    )
    resolution = hex_records[0].resolution if hex_records else DEFAULT_H3_RESOLUTION

    return DiscoverySearchResponse(
        city_slug=req.city_slug,
        business_category=req.business_category,
        service_mode=resolved_mode,
        resolution=resolution,
        total_hexes_evaluated=len(hex_records),
        hexes_within_budget=within_budget_count,
        budget_applied={
            "max_monthly_rent_inr": req.max_monthly_rent_inr,
            "max_setup_capex_inr": req.max_setup_capex_inr,
            "area_sqft": req.area_sqft,
            "min_viability_score": req.min_viability_score,
        },
        auto_precomputed=auto_precomputed,
        top_areas=top_areas,
        summary=_build_discovery_summary(
            city_name=city_name,
            resolved_mode=resolved_mode,
            total_hexes_evaluated=len(hex_records),
            hexes_within_budget=within_budget_count,
            has_budget_cap=has_budget_cap,
            top_areas=top_areas,
        ),
    )


def build_hex_grid_geojson(
    city_slug: str,
    business_category: str,
    service_mode: Optional[str] = None,
    max_monthly_rent_inr: Optional[float] = None,
    max_setup_capex_inr: Optional[float] = None,
    area_sqft: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> HexGridFeatureCollection:
    """Build a lightweight GeoJSON choropleth matching POST /api/v1/discovery/search."""
    resolved_mode = resolve_service_mode(business_category, service_mode)
    hex_records, auto_precomputed = ensure_hex_scores(
        city_slug=city_slug,
        business_category=business_category,
        service_mode=resolved_mode,
        db_path=db_path,
    )

    evaluated_all, ranked_candidates, _ = _evaluate_and_rank_hexes(
        hex_records,
        max_monthly_rent_inr=max_monthly_rent_inr,
        max_setup_capex_inr=max_setup_capex_inr,
        area_sqft=area_sqft,
        min_viability_score=None,
        include_over_budget_fallback=True,
    )

    rank_by_hex: Dict[str, int] = {}
    for rank_idx, item in enumerate(ranked_candidates[:10], start=1):
        rank_by_hex[str(item["record"].hex_id)] = rank_idx

    features: List[Dict[str, Any]] = []
    scores: List[float] = []
    for item in evaluated_all:
        hex_rec: HexScoreRecord = item["record"]
        score_val = float(hex_rec.viability_score)
        scores.append(score_val)
        rank_val = rank_by_hex.get(hex_rec.hex_id)

        features.append(
            {
                "type": "Feature",
                "geometry": hex_rec.boundary_geojson,
                "properties": {
                    "hex_id": hex_rec.hex_id,
                    "locality_label": hex_rec.locality_label,
                    "center_lat": hex_rec.center_lat,
                    "center_lng": hex_rec.center_lng,
                    "viability_score": score_val,
                    "grade": hex_rec.grade,
                    "estimated_rent_mid": hex_rec.estimated_rent_mid,
                    "effective_monthly_rent_inr": item["effective_monthly_rent_inr"],
                    "population_density_per_sqkm": hex_rec.population_density_per_sqkm,
                    "cluster_state": hex_rec.cluster_state,
                    "is_top_10": rank_val is not None,
                    "rank": rank_val,
                    "budget_fit": item["budget_fit"],
                },
            }
        )

    score_min = min(scores) if scores else 0.0
    score_max = max(scores) if scores else 0.0

    return HexGridFeatureCollection(
        city_slug=city_slug,
        business_category=business_category,  # type: ignore[arg-type]
        service_mode=resolved_mode,
        total_hexes=len(features),
        score_min=score_min,
        score_max=score_max,
        auto_precomputed=auto_precomputed,
        features=features,
    )


def shortlist_discovered_hex(
    req: ShortlistHexRequest,
    user_id: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> SavedSiteDetail:
    """Reconstruct full spatial + unit-economics telemetry for a hex and save to shortlist."""
    resolved_mode = resolve_service_mode(req.business_category, req.service_mode)
    hex_rec = h3_store.get_hex_score_by_id(
        hex_id=req.hex_id,
        business_category=req.business_category,
        service_mode=resolved_mode,
        db_path=db_path,
    )
    if hex_rec is None:
        ensure_hex_scores(
            city_slug=req.city_slug,
            business_category=req.business_category,
            service_mode=resolved_mode,
            db_path=db_path,
        )
        hex_rec = h3_store.get_hex_score_by_id(
            hex_id=req.hex_id,
            business_category=req.business_category,
            service_mode=resolved_mode,
            db_path=db_path,
        )

    if hex_rec is None or hex_rec.city_slug != req.city_slug:
        raise KeyError(
            f"Discovered H3 hex '{req.hex_id}' was not found in {req.city_slug} "
            f"({req.business_category}, {resolved_mode})."
        )

    city_name = str(PILOT_CITIES[req.city_slug]["name"])
    raw_pois, wp_cells = _load_city_source_data(req.city_slug)
    prepared_pois = _prepare_classified_pois_for_category(raw_pois, req.business_category)

    if resolved_mode == "delivery":
        polygon = build_fallback_isochrone(
            lat=hex_rec.center_lat,
            lng=hex_rec.center_lng,
            travel_time_min=DEFAULT_DELIVERY_TRAVEL_MIN,
        )
        area_sqkm = compute_polygon_area_sqkm(polygon)
        search_radius_m = max(
            400,
            int(round(math.sqrt(max(0.01, area_sqkm) * 1_000_000.0 / math.pi))),
        )
        catchment = CatchmentInfo(
            mode="delivery",
            radius_m=search_radius_m,
            travel_time_min=DEFAULT_DELIVERY_TRAVEL_MIN,
            provider="estimated-road-isochrone",
            area_sqkm=area_sqkm,
            polygon=polygon,
        )
    else:
        polygon = None
        search_radius_m = DEFAULT_WALK_IN_RADIUS_M
        area_sqkm = round(math.pi * (search_radius_m / 1000.0) ** 2, 2)
        catchment = CatchmentInfo(
            mode="walk_in",
            radius_m=search_radius_m,
            travel_time_min=None,
            provider="geodesic-radius",
            area_sqkm=area_sqkm,
            polygon=None,
        )

    buckets, counts_dict = _filter_classified_pois(
        prepared_pois,
        origin_lat=hex_rec.center_lat,
        origin_lng=hex_rec.center_lng,
        radius_m=search_radius_m,
        polygon=polygon,
    )
    pop_metrics = _compute_hex_population(
        wp_cells=wp_cells,
        lat=hex_rec.center_lat,
        lng=hex_rec.center_lng,
        radius_m=search_radius_m,
        area_sqkm=area_sqkm,
        polygon=polygon,
        city_name=city_name,
    )
    scoring = score_site(
        lat=hex_rec.center_lat,
        lng=hex_rec.center_lng,
        radius_m=search_radius_m,
        business_category=req.business_category,
        pois=buckets,
        city_name=city_name,
        service_mode=resolved_mode,
        effective_radius_m=search_radius_m,
        population=pop_metrics,
        area_sqkm=area_sqkm,
        polygon=polygon,
        user_rent_inr_sqft=req.user_rent_inr_sqft,
    )

    data_source = (
        "postgis-geofabrik"
        if is_postgis_enabled() and has_ingested_city(req.city_slug)
        else "h3-pilot-snapshot"
    )
    site_analysis = SiteAnalyzeResponse(
        location=LocationSummary(
            lat=hex_rec.center_lat,
            lng=hex_rec.center_lng,
            city_name=city_name,
        ),
        radius_m=search_radius_m,
        business_category=req.business_category,
        cache_hit=False,
        data_source=data_source,
        counts=POICounts(**counts_dict),
        pois=POIBuckets(**buckets),
        catchment=catchment,
        scoring=scoring,
    )

    effective_area = int(req.area_sqft or hex_rec.default_area_sqft)
    effective_rent = float(scoring.estimated_rent_inr_sqft.effective_rent_inr_sqft)
    sub = scoring.factor_breakdown.sub_scores
    unit_economics = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category=req.business_category,
            rent_per_sqft_inr=effective_rent,
            area_sqft=effective_area,
            viability_score=scoring.viability_score,
            demand_pull=sub.demand_pull,
            competitive_headroom=sub.competitive_headroom,
        )
    )

    cat_label = str(CATEGORY_PROFILES[req.business_category]["label"])
    resolved_label = (req.label or "").strip() or f"{hex_rec.locality_label} • {cat_label}"

    return shortlist_store.save_site(
        label=resolved_label,
        site_analysis=site_analysis,
        unit_economics=unit_economics,
        notes=req.notes,
        user_id=user_id,
        project_id=req.project_id,
        db_path=db_path,
    )


def get_discovery_coverage(
    db_path: Optional[Path] = None,
) -> DiscoveryCoverageResponse:
    """Return precomputed H3 discovery readiness stats for Lucknow and Jaipur."""
    stats = h3_store.get_h3_coverage_stats(db_path=db_path)
    cities: List[DiscoveryCoverageCity] = []
    total_rows = 0

    for slug, meta in PILOT_CITIES.items():
        city_stats = stats.get(slug, {})
        unique_hexes = int(city_stats.get("hex_count", 0))
        city_rows = int(city_stats.get("total_rows", 0))
        total_rows += city_rows
        cities.append(
            DiscoveryCoverageCity(
                city_slug=slug,
                city_name=str(meta["name"]),
                unique_hexes=unique_hexes,
                total_records=city_rows,
                resolution=DEFAULT_H3_RESOLUTION,
                ready=city_rows > 0,
            )
        )

    return DiscoveryCoverageResponse(
        cities=cities,
        total_precomputed_rows=total_rows,
    )
