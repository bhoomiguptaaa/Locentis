from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Tuple, Union

from app.models.geo_semantic_schemas import EvidenceAnchor, GeoFact
from app.models.schemas import NormalizedPOI, SiteAnalyzeResponse

QUADRANT_KEYS: Tuple[str, ...] = ("NW", "NE", "SW", "SE")

COMPETITOR_DETAIL_LIMIT = 5
ANCHOR_DETAIL_LIMIT = 5
COMPLEMENTARY_DETAIL_LIMIT = 3
GROUP_ANCHOR_POI_LIMIT = 15

CATEGORY_DISPLAY_NAMES: Dict[str, str] = {
    "cafe_fnb": "Cafes & F&B",
    "cloud_kitchen": "Cloud Kitchen",
    "retail": "Retail",
    "tech_coworking": "Tech & Coworking",
    "health_wellness": "Health & Wellness",
    "quick_commerce": "Quick Commerce",
}


def _dedupe_numeric_tokens(raw_numbers: Iterable[Any]) -> List[float]:
    """Normalize unique finite numeric values while preserving emission order."""
    tokens: List[float] = []
    seen: set = set()
    for val in raw_numbers:
        if val is None or isinstance(val, bool):
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(num):
            continue
        rounded = round(num, 4)
        if rounded not in seen:
            seen.add(rounded)
            tokens.append(rounded)
    return tokens


def _sort_pois(pois: List[NormalizedPOI]) -> List[NormalizedPOI]:
    return sorted(pois, key=lambda poi: (float(poi.distance_m), str(poi.id)))


def _format_num(value: float) -> str:
    return f"{int(round(value))}" if abs(value - round(value)) < 1e-6 else f"{value:g}"


def _build_poi_distance_facts(
    *,
    pois: List[NormalizedPOI],
    id_prefix: str,
    role_label: str,
    limit: int,
) -> List[GeoFact]:
    facts: List[GeoFact] = []
    for idx, poi in enumerate(_sort_pois(pois)[:limit], start=1):
        dist_exact = round(float(poi.distance_m), 1)
        dist_int = int(round(dist_exact))
        facts.append(
            GeoFact(
                fact_id=f"{id_prefix}-{idx}",
                category="distance",
                statement=(
                    f"Nearest {role_label} #{idx}: {poi.name} ({poi.osm_type}) sits "
                    f"{dist_int}m ({dist_exact}m) from the target pin."
                ),
                values={
                    "rank": idx,
                    "poi_id": poi.id,
                    "name": poi.name,
                    "osm_type": poi.osm_type,
                    "bucket": poi.bucket,
                    "distance_m": dist_exact,
                    "distance_m_rounded": dist_int,
                    "lat": poi.lat,
                    "lng": poi.lng,
                },
                numeric_tokens=_dedupe_numeric_tokens([dist_int, dist_exact]),
                source_type="spatial_scan",
                source_ref=f"osm:{poi.id}",
                evidence=EvidenceAnchor(
                    target_type="poi",
                    lat=float(poi.lat),
                    lng=float(poi.lng),
                    poi_ids=[poi.id],
                    label=poi.name,
                ),
            )
        )
    return facts


def compile_scan_facts(
    site_analysis: Union[SiteAnalyzeResponse, Dict[str, Any]],
) -> List[GeoFact]:
    """Compile a SiteAnalyzeResponse into deterministic, geometry-anchored atomic facts."""
    site = (
        site_analysis
        if isinstance(site_analysis, SiteAnalyzeResponse)
        else SiteAnalyzeResponse.model_validate(site_analysis)
    )

    lat = float(site.location.lat)
    lng = float(site.location.lng)
    city_label = (site.location.city_name or "India Pin").strip()
    cat_label = CATEGORY_DISPLAY_NAMES.get(
        site.business_category, site.business_category
    )
    scoring = site.scoring
    breakdown = scoring.factor_breakdown
    sub = breakdown.sub_scores
    weights = breakdown.normalized_weights
    contrib = breakdown.contributions
    counts = site.counts
    catchment = site.catchment

    competitors = _sort_pois(site.pois.competitors)
    anchors = _sort_pois(site.pois.demand_anchors)
    synergies = _sort_pois(site.pois.complementary)

    comp_group_ids = [p.id for p in competitors[:GROUP_ANCHOR_POI_LIMIT]]
    anchor_group_ids = [p.id for p in anchors[:GROUP_ANCHOR_POI_LIMIT]]
    syn_group_ids = [p.id for p in synergies[:GROUP_ANCHOR_POI_LIMIT]]

    service_mode = catchment.mode if catchment is not None else "walk_in"
    effective_radius_m = int(catchment.radius_m if catchment is not None else site.radius_m)

    facts: List[GeoFact] = []

    # 1. Core LVI Score & Factor Breakdown
    facts.append(
        GeoFact(
            fact_id="F-SCORE-LVI",
            category="score",
            statement=(
                f"{city_label} pin ({lat:.4f}°, {lng:.4f}°) scores "
                f"{scoring.viability_score}/100 (Grade {scoring.grade}, "
                f"{scoring.confidence} confidence) for {cat_label}."
            ),
            values={
                "viability_score": scoring.viability_score,
                "grade": scoring.grade,
                "confidence": scoring.confidence,
                "business_category": site.business_category,
                "city_name": city_label,
                "lat": round(lat, 4),
                "lng": round(lng, 4),
            },
            numeric_tokens=_dedupe_numeric_tokens(
                [scoring.viability_score, round(lat, 4), round(lng, 4)]
            ),
            source_type="scoring_engine",
            source_ref="lvi_scoring_v2",
            evidence=EvidenceAnchor(
                target_type="pin",
                lat=lat,
                lng=lng,
                label=f"{city_label} Target Pin",
            ),
        )
    )

    factor_specs = [
        (
            "F-SCORE-DEMAND",
            "Demand Pull",
            sub.demand_pull,
            weights.demand,
            contrib.demand,
            anchor_group_ids,
        ),
        (
            "F-SCORE-COMP",
            "Competitive Headroom",
            sub.competitive_headroom,
            weights.competition,
            contrib.competition,
            comp_group_ids,
        ),
        (
            "F-SCORE-SYNERGY",
            "Ecosystem Synergy",
            sub.ecosystem_synergy,
            weights.synergy,
            contrib.synergy,
            syn_group_ids,
        ),
        (
            "F-SCORE-ACCESS",
            "Accessibility",
            sub.accessibility,
            weights.accessibility,
            contrib.accessibility,
            anchor_group_ids,
        ),
    ]

    for fact_id, factor_name, sub_val, w_val, pts_val, poi_ids in factor_specs:
        w_pct = round(float(w_val) * 100.0, 1)
        anchor_type = (
            "poi_group"
            if poi_ids and fact_id != "F-SCORE-ACCESS"
            else "pin"
        )
        facts.append(
            GeoFact(
                fact_id=fact_id,
                category="score",
                statement=(
                    f"{factor_name} sub-score is {sub_val}/100 at {_format_num(w_pct)}% "
                    f"weight, contributing +{pts_val} pts to overall LVI."
                ),
                values={
                    "factor": factor_name,
                    "sub_score": sub_val,
                    "weight": w_val,
                    "weight_pct": w_pct,
                    "contribution_pts": pts_val,
                },
                numeric_tokens=_dedupe_numeric_tokens(
                    [sub_val, w_val, w_pct, int(round(w_pct)), pts_val]
                ),
                source_type="scoring_engine",
                source_ref=f"lvi_factor:{fact_id}",
                evidence=EvidenceAnchor(
                    target_type=anchor_type,
                    lat=lat,
                    lng=lng,
                    poi_ids=poi_ids if anchor_type == "poi_group" else [],
                    label=factor_name,
                ),
            )
        )

    # 2. Catchment Counts
    combined_group_ids = (anchor_group_ids[:5] + comp_group_ids[:5] + syn_group_ids[:5])
    count_specs = [
        (
            "F-COUNT-COMP",
            "competitors",
            counts.competitors,
            comp_group_ids,
            f"{counts.competitors} direct {cat_label} competitors detected within the {service_mode} catchment.",
        ),
        (
            "F-COUNT-ANCHOR",
            "demand_anchors",
            counts.demand_anchors,
            anchor_group_ids,
            f"{counts.demand_anchors} footfall/order demand anchors detected inside the catchment.",
        ),
        (
            "F-COUNT-SYNERGY",
            "complementary",
            counts.complementary,
            syn_group_ids,
            f"{counts.complementary} complementary synergy POIs detected inside the catchment.",
        ),
        (
            "F-COUNT-TOTAL",
            "total",
            counts.total,
            combined_group_ids,
            f"{counts.total} total categorized OpenStreetMap POIs scanned ({counts.competitors} competitors, {counts.demand_anchors} anchors, {counts.complementary} complementary).",
        ),
    ]

    for fact_id, bucket_key, count_val, group_ids, stmt in count_specs:
        toks = [count_val]
        if fact_id == "F-COUNT-TOTAL":
            toks.extend([counts.competitors, counts.demand_anchors, counts.complementary])
        facts.append(
            GeoFact(
                fact_id=fact_id,
                category="count",
                statement=stmt,
                values={"bucket": bucket_key, "count": count_val},
                numeric_tokens=_dedupe_numeric_tokens(toks),
                source_type="spatial_scan",
                source_ref=site.data_source,
                evidence=EvidenceAnchor(
                    target_type="poi_group" if group_ids else "pin",
                    lat=lat,
                    lng=lng,
                    poi_ids=group_ids,
                    label=f"{bucket_key} ({count_val})",
                ),
            )
        )

    # 3. Nearest Individual POIs
    facts.extend(
        _build_poi_distance_facts(
            pois=competitors,
            id_prefix="F-DIST-COMP",
            role_label="competitor",
            limit=COMPETITOR_DETAIL_LIMIT,
        )
    )
    facts.extend(
        _build_poi_distance_facts(
            pois=anchors,
            id_prefix="F-DIST-ANCHOR",
            role_label="demand anchor",
            limit=ANCHOR_DETAIL_LIMIT,
        )
    )
    facts.extend(
        _build_poi_distance_facts(
            pois=synergies,
            id_prefix="F-DIST-SYNERGY",
            role_label="complementary POI",
            limit=COMPLEMENTARY_DETAIL_LIMIT,
        )
    )

    # 4. Rent Facts (Benchmark Model Estimate vs. Active User Quote)
    rent = scoring.estimated_rent_inr_sqft
    facts.append(
        GeoFact(
            fact_id="F-RENT-EST",
            category="rent",
            statement=(
                f"Model benchmark commercial rent estimate is ₹{rent.min}–₹{rent.max}/sq.ft/mo "
                f"(midpoint ₹{rent.mid}/sq.ft/mo, {rent.city_tier}; model estimate only)."
            ),
            values={
                "min": rent.min,
                "mid": rent.mid,
                "max": rent.max,
                "city_tier": rent.city_tier,
                "source": "model_estimate",
                "is_model_estimate": True,
            },
            numeric_tokens=_dedupe_numeric_tokens([rent.min, rent.mid, rent.max]),
            source_type="scoring_engine",
            source_ref="indian_rent_benchmark",
            evidence=EvidenceAnchor(
                target_type="pin",
                lat=lat,
                lng=lng,
                label="Model Rent Benchmark",
            ),
        )
    )

    if rent.source == "user_quoted" and rent.user_quoted_inr_sqft is not None:
        quoted = float(rent.user_quoted_inr_sqft)
        delta_pct = (
            float(rent.delta_vs_estimate_pct)
            if rent.delta_vs_estimate_pct is not None
            else round(((quoted - float(rent.mid)) / max(1.0, float(rent.mid))) * 100.0, 1)
        )
        direction = "above" if delta_pct > 0 else ("below" if delta_pct < 0 else "equal to")
        facts.append(
            GeoFact(
                fact_id="F-RENT-QUOTED",
                category="rent",
                statement=(
                    f"User-quoted actual landlord rent is ₹{_format_num(quoted)}/sq.ft/mo, "
                    f"which is {abs(delta_pct)}% {direction} the ₹{rent.mid}/sq.ft/mo model estimate."
                ),
                values={
                    "user_quoted_inr_sqft": quoted,
                    "benchmark_mid_inr_sqft": rent.mid,
                    "delta_vs_estimate_pct": delta_pct,
                },
                numeric_tokens=_dedupe_numeric_tokens(
                    [quoted, delta_pct, abs(delta_pct), rent.mid]
                ),
                source_type="user_input",
                source_ref="user_rent_override",
                evidence=EvidenceAnchor(
                    target_type="pin",
                    lat=lat,
                    lng=lng,
                    label=f"User Quoted Rent ₹{_format_num(quoted)}/sq.ft/mo",
                ),
            )
        )
        facts.append(
            GeoFact(
                fact_id="F-RENT-EFF",
                category="rent",
                statement=(
                    f"Active effective lease rate is ₹{_format_num(rent.effective_rent_inr_sqft)}/sq.ft/mo "
                    f"(from user-quoted input)."
                ),
                values={
                    "effective_rent_inr_sqft": rent.effective_rent_inr_sqft,
                    "source": "user_quoted",
                },
                numeric_tokens=_dedupe_numeric_tokens([rent.effective_rent_inr_sqft]),
                source_type="user_input",
                source_ref="user_rent_override",
                evidence=EvidenceAnchor(
                    target_type="pin",
                    lat=lat,
                    lng=lng,
                    label=f"Effective Rent ₹{_format_num(rent.effective_rent_inr_sqft)}/sq.ft/mo",
                ),
            )
        )
    else:
        facts.append(
            GeoFact(
                fact_id="F-RENT-EFF",
                category="rent",
                statement=(
                    f"Active effective lease rate uses the ₹{_format_num(rent.effective_rent_inr_sqft)}/sq.ft/mo "
                    f"model estimate (replace with your quoted landlord rate for final ROI)."
                ),
                values={
                    "effective_rent_inr_sqft": rent.effective_rent_inr_sqft,
                    "source": "model_estimate",
                },
                numeric_tokens=_dedupe_numeric_tokens([rent.effective_rent_inr_sqft]),
                source_type="scoring_engine",
                source_ref="indian_rent_benchmark",
                evidence=EvidenceAnchor(
                    target_type="pin",
                    lat=lat,
                    lng=lng,
                    label=f"Estimated Effective Rent ₹{_format_num(rent.effective_rent_inr_sqft)}/sq.ft/mo",
                ),
            )
        )

    # 5. WorldPop Population Metrics
    pop = scoring.population
    if pop is not None:
        facts.append(
            GeoFact(
                fact_id="F-POP-TOTAL",
                category="population",
                statement=(
                    f"Catchment residential population is estimated at ~{pop.estimated_population:,} "
                    f"residents ({pop.density_per_sqkm:,} people/km², {pop.density_tier} tier across "
                    f"{pop.cells_sampled} sampled cells, source={pop.source}, {pop.dataset_year})."
                ),
                values={
                    "estimated_population": pop.estimated_population,
                    "density_per_sqkm": pop.density_per_sqkm,
                    "density_tier": pop.density_tier,
                    "cells_sampled": pop.cells_sampled,
                    "dataset_year": pop.dataset_year,
                    "source": pop.source,
                },
                numeric_tokens=_dedupe_numeric_tokens(
                    [
                        pop.estimated_population,
                        pop.density_per_sqkm,
                        pop.cells_sampled,
                        pop.dataset_year,
                    ]
                ),
                source_type="worldpop",
                source_ref=pop.source,
                evidence=EvidenceAnchor(
                    target_type="catchment",
                    lat=lat,
                    lng=lng,
                    label=f"WorldPop ~{pop.estimated_population:,} residents",
                ),
            )
        )

    # 6. Catchment Geometry Summary
    area_sqkm = (
        float(catchment.area_sqkm)
        if catchment is not None
        else round(math.pi * (effective_radius_m / 1000.0) ** 2, 2)
    )
    radius_km = round(effective_radius_m / 1000.0, 2)
    provider = catchment.provider if catchment is not None else "geodesic-radius"
    travel_time_min = catchment.travel_time_min if catchment is not None else None
    if service_mode == "delivery" and travel_time_min is not None:
        catch_stmt = (
            f"Delivery catchment covers {area_sqkm} km² ({effective_radius_m}m / {radius_km}km eq. radius) "
            f"within a {travel_time_min}-minute road-network isochrone ({provider})."
        )
    else:
        catch_stmt = (
            f"Walk-in catchment spans a {effective_radius_m}m ({radius_km} km) geodesic radius "
            f"covering {area_sqkm} km² ({provider})."
        )

    facts.append(
        GeoFact(
            fact_id="F-CATCHMENT",
            category="catchment",
            statement=catch_stmt,
            values={
                "service_mode": service_mode,
                "radius_m": effective_radius_m,
                "radius_km": radius_km,
                "area_sqkm": area_sqkm,
                "travel_time_min": travel_time_min,
                "provider": provider,
            },
            numeric_tokens=_dedupe_numeric_tokens(
                [area_sqkm, effective_radius_m, radius_km, site.radius_m, travel_time_min]
            ),
            source_type="spatial_scan",
            source_ref=f"catchment:{provider}",
            evidence=EvidenceAnchor(
                target_type="catchment",
                lat=lat,
                lng=lng,
                label=f"{service_mode} catchment ({area_sqkm} km²)",
            ),
        )
    )

    # 7. Directional Quadrants
    best_dir = scoring.recommended_micro_direction
    best_q = scoring.quadrants[best_dir]
    facts.append(
        GeoFact(
            fact_id="F-QUAD-BEST",
            category="quadrant",
            statement=(
                f"{best_dir} is the top recommended micro-quadrant with a {best_q.net_opportunity_index}/100 "
                f"net opportunity index ({best_q.demand_anchors} anchors, {best_q.competitors} competitors, "
                f"{best_q.complementary} complementary venues)."
            ),
            values={
                "quadrant": best_dir,
                "net_opportunity_index": best_q.net_opportunity_index,
                "demand_anchors": best_q.demand_anchors,
                "competitors": best_q.competitors,
                "complementary": best_q.complementary,
            },
            numeric_tokens=_dedupe_numeric_tokens(
                [
                    best_q.net_opportunity_index,
                    best_q.demand_anchors,
                    best_q.competitors,
                    best_q.complementary,
                ]
            ),
            source_type="scoring_engine",
            source_ref=f"quadrant:{best_dir}",
            evidence=EvidenceAnchor(
                target_type="quadrant",
                lat=lat,
                lng=lng,
                quadrant=best_dir,
                label=f"{best_dir} Quadrant (Best)",
            ),
        )
    )

    for q_key in QUADRANT_KEYS:
        if q_key not in scoring.quadrants:
            continue
        qm = scoring.quadrants[q_key]
        facts.append(
            GeoFact(
                fact_id=f"F-QUAD-{q_key}",
                category="quadrant",
                statement=(
                    f"{q_key} compass quadrant records {qm.net_opportunity_index}/100 net opportunity "
                    f"({qm.demand_anchors} demand anchors, {qm.competitors} competitors, {qm.complementary} complementary)."
                ),
                values={
                    "quadrant": q_key,
                    "net_opportunity_index": qm.net_opportunity_index,
                    "demand_anchors": qm.demand_anchors,
                    "competitors": qm.competitors,
                    "complementary": qm.complementary,
                },
                numeric_tokens=_dedupe_numeric_tokens(
                    [
                        qm.net_opportunity_index,
                        qm.demand_anchors,
                        qm.competitors,
                        qm.complementary,
                    ]
                ),
                source_type="scoring_engine",
                source_ref=f"quadrant:{q_key}",
                evidence=EvidenceAnchor(
                    target_type="quadrant",
                    lat=lat,
                    lng=lng,
                    quadrant=q_key,
                    label=f"{q_key} Quadrant",
                ),
            )
        )

    # 8. Cluster Dynamics
    cd = scoring.cluster_dynamics
    facts.append(
        GeoFact(
            fact_id="F-CLUSTER-STATE",
            category="cluster",
            statement=(
                f"Cluster state is '{cd.cluster_state}' across {cd.competitor_count} competitors: "
                f"+{cd.agglomeration_bonus} pts agglomeration lift, -{cd.cannibalization_penalty} pts "
                f"cannibalization penalty ({breakdown.cannibalization_count} close rivals)."
            ),
            values={
                "cluster_state": cd.cluster_state,
                "competitor_count": cd.competitor_count,
                "agglomeration_bonus": cd.agglomeration_bonus,
                "cannibalization_penalty": cd.cannibalization_penalty,
                "cannibalization_count": breakdown.cannibalization_count,
            },
            numeric_tokens=_dedupe_numeric_tokens(
                [
                    cd.competitor_count,
                    cd.agglomeration_bonus,
                    cd.cannibalization_penalty,
                    -cd.cannibalization_penalty,
                    breakdown.cannibalization_count,
                ]
            ),
            source_type="scoring_engine",
            source_ref=f"cluster:{cd.cluster_state}",
            evidence=EvidenceAnchor(
                target_type="poi_group" if comp_group_ids else "pin",
                lat=lat,
                lng=lng,
                poi_ids=comp_group_ids,
                label=f"Cluster: {cd.cluster_state}",
            ),
        )
    )

    # 9. Active Risk Flags
    for idx, flag in enumerate(scoring.risk_flags, start=1):
        if flag == "HYPER_LOCAL_CANNIBALIZATION":
            stmt = (
                f"Risk flag HYPER_LOCAL_CANNIBALIZATION active: {breakdown.cannibalization_count} "
                f"direct competitor(s) sit inside the hyper-local street zone, applying -{breakdown.cannibalization_penalty} pts penalty."
            )
            toks = [
                breakdown.cannibalization_count,
                breakdown.cannibalization_penalty,
                -breakdown.cannibalization_penalty,
                200,
            ]
            poi_ids = comp_group_ids[: max(1, breakdown.cannibalization_count or 1)]
            target_t = "poi_group" if poi_ids else "pin"
        elif flag == "LOW_ANCHOR_DENSITY":
            stmt = (
                f"Risk flag LOW_ANCHOR_DENSITY active: {counts.demand_anchors} mapped demand anchors "
                f"yield modest anchor draw (Demand Pull {sub.demand_pull}/100)."
            )
            toks = [counts.demand_anchors, sub.demand_pull]
            poi_ids = []
            target_t = "pin"
        elif flag == "SATURATED_CATCHMENT":
            stmt = (
                f"Risk flag SATURATED_CATCHMENT active: {counts.competitors} competitors depress "
                f"Competitive Headroom to {sub.competitive_headroom}/100."
            )
            toks = [counts.competitors, sub.competitive_headroom]
            poi_ids = comp_group_ids
            target_t = "poi_group" if poi_ids else "pin"
        elif flag == "SPARSE_OSM_DATA":
            stmt = (
                f"Risk flag SPARSE_OSM_DATA active: only {counts.total} mapped OSM POIs found; "
                f"manual field verification is recommended."
            )
            toks = [counts.total]
            poi_ids = []
            target_t = "pin"
        else:
            stmt = f"Risk flag {flag} active for this site evaluation."
            toks = []
            poi_ids = []
            target_t = "pin"

        facts.append(
            GeoFact(
                fact_id=f"F-RISK-{idx}",
                category="risk",
                statement=stmt,
                values={"flag": flag},
                numeric_tokens=_dedupe_numeric_tokens(toks),
                source_type="scoring_engine",
                source_ref=f"risk_flag:{flag}",
                evidence=EvidenceAnchor(
                    target_type=target_t,
                    lat=lat,
                    lng=lng,
                    poi_ids=poi_ids,
                    label=flag,
                ),
            )
        )

    return facts
