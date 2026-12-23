from __future__ import annotations

import math
from typing import Any, Dict, Tuple

from fastapi import APIRouter, HTTPException

from app.db.postgis_store import (
    get_ingested_city_stats,
    get_worldpop_city_stats,
    has_ingested_city,
    is_postgis_enabled,
    query_postgis_pois,
    query_postgis_pois_in_polygon,
)
from app.db.spatial_cache import build_cache_key, get_cached_scan, save_cached_scan
from app.models.schemas import (
    BusinessCategory,
    CatchmentInfo,
    CategoryProfileDetail,
    HealthResponse,
    LocationSummary,
    POICounts,
    PilotCityCoverage,
    PopulationMetrics,
    SiteAnalyzeRequest,
    SiteAnalyzeResponse,
    SiteRescoreRequest,
    SiteScanRequest,
    SiteScanResponse,
    SpatialCoverageResponse,
)
from app.services.isochrone_service import (
    get_delivery_isochrone,
    point_in_geojson_polygon,
)
from app.services.overpass_service import (
    OverpassUnavailableError,
    fetch_spatial_pois,
)
from app.services.pilot_cities import (
    get_pilot_city_for_coords,
    list_pilot_cities,
)
from app.services.scoring_service import get_category_profile_details, score_site
from app.services.worldpop_service import estimate_catchment_population

router = APIRouter()


def _summarize_buckets(pois: Dict[str, Any]) -> Dict[str, Any]:
    counts = {
        "competitors": len(pois.get("competitors", [])),
        "demand_anchors": len(pois.get("demand_anchors", [])),
        "complementary": len(pois.get("complementary", [])),
    }
    counts["total"] = (
        counts["competitors"] + counts["demand_anchors"] + counts["complementary"]
    )
    return {"counts": counts, "pois": pois}


def _filter_pois_by_polygon(
    scan_result: Dict[str, Any],
    polygon: Dict[str, Any],
) -> Dict[str, Any]:
    raw_pois = scan_result.get("pois", {})
    filtered_pois = {
        bucket: [
            poi
            for poi in raw_pois.get(bucket, [])
            if point_in_geojson_polygon(float(poi["lng"]), float(poi["lat"]), polygon)
        ]
        for bucket in ("competitors", "demand_anchors", "complementary")
    }
    return _summarize_buckets(filtered_pois)


async def _resolve_scan_data(
    payload: SiteScanRequest,
) -> Tuple[bool, str, Dict[str, Any], CatchmentInfo]:
    """Resolve POIs via walk-in geodesic radius or delivery travel-time isochrone."""
    if payload.service_mode == "delivery":
        iso = await get_delivery_isochrone(
            lat=payload.lat,
            lng=payload.lng,
            travel_time_min=payload.travel_time_min,
        )
        catchment = CatchmentInfo(
            mode="delivery",
            radius_m=int(iso["effective_radius_m"]),
            travel_time_min=payload.travel_time_min,
            provider=iso["provider"],
            area_sqkm=float(iso["area_sqkm"]),
            polygon=iso["polygon"],
        )

        if is_postgis_enabled():
            pg_pois = query_postgis_pois_in_polygon(
                lat=payload.lat,
                lng=payload.lng,
                polygon_geojson=iso["polygon"],
                business_category=payload.business_category,
            )
            if pg_pois is not None:
                return True, "postgis-geofabrik", _summarize_buckets(pg_pois), catchment

            pilot_city = get_pilot_city_for_coords(payload.lat, payload.lng)
            if pilot_city is not None and has_ingested_city(pilot_city["slug"]):
                empty_buckets = {
                    "competitors": [],
                    "demand_anchors": [],
                    "complementary": [],
                }
                return (
                    True,
                    "postgis-geofabrik",
                    _summarize_buckets(empty_buckets),
                    catchment,
                )

        cache_key = build_cache_key(
            lat=payload.lat,
            lng=payload.lng,
            radius_m=catchment.radius_m,
            business_category=payload.business_category,
            service_mode="delivery",
            travel_time_min=payload.travel_time_min,
        )
        cached = get_cached_scan(cache_key)
        if cached is not None:
            return True, "sqlite-cache", cached, catchment

        overpass_radius = min(3000, max(500, int(iso["max_radius_m"])))
        try:
            fresh_result = await fetch_spatial_pois(
                lat=payload.lat,
                lng=payload.lng,
                radius_m=overpass_radius,
                business_category=payload.business_category,
            )
        except OverpassUnavailableError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "overpass_unavailable",
                    "message": str(exc),
                },
            ) from exc

        filtered = _filter_pois_by_polygon(fresh_result, iso["polygon"])
        save_cached_scan(
            cache_key=cache_key,
            lat=payload.lat,
            lng=payload.lng,
            radius_m=catchment.radius_m,
            business_category=payload.business_category,
            payload=filtered,
        )
        return False, "openstreetmap-overpass", filtered, catchment

    # Default circular Walk-In mode
    walk_area_sqkm = round(math.pi * (payload.radius_m / 1000.0) ** 2, 2)
    catchment = CatchmentInfo(
        mode="walk_in",
        radius_m=payload.radius_m,
        travel_time_min=None,
        provider="geodesic-radius",
        area_sqkm=walk_area_sqkm,
        polygon=None,
    )

    if is_postgis_enabled():
        pg_pois = query_postgis_pois(
            lat=payload.lat,
            lng=payload.lng,
            radius_m=payload.radius_m,
            business_category=payload.business_category,
        )
        if pg_pois is not None:
            return True, "postgis-geofabrik", _summarize_buckets(pg_pois), catchment

        pilot_city = get_pilot_city_for_coords(payload.lat, payload.lng)
        if pilot_city is not None and has_ingested_city(pilot_city["slug"]):
            empty_buckets = {
                "competitors": [],
                "demand_anchors": [],
                "complementary": [],
            }
            return (
                True,
                "postgis-geofabrik",
                _summarize_buckets(empty_buckets),
                catchment,
            )

    cache_key = build_cache_key(
        lat=payload.lat,
        lng=payload.lng,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
    )

    cached = get_cached_scan(cache_key)
    if cached is not None:
        return True, "sqlite-cache", cached, catchment

    try:
        fresh_result = await fetch_spatial_pois(
            lat=payload.lat,
            lng=payload.lng,
            radius_m=payload.radius_m,
            business_category=payload.business_category,
        )
    except OverpassUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "overpass_unavailable",
                "message": str(exc),
            },
        ) from exc

    save_cached_scan(
        cache_key=cache_key,
        lat=payload.lat,
        lng=payload.lng,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        payload=fresh_result,
    )
    return False, "openstreetmap-overpass", fresh_result, catchment


@router.get("/api/health", response_model=HealthResponse, tags=["Health"])
def health_check() -> HealthResponse:
    """Return service health metadata for Locentis Geospatial Intelligence API."""
    pg_enabled = is_postgis_enabled()
    ingested_cities = get_ingested_city_stats() if pg_enabled else {}
    return HealthResponse(
        status="ok",
        service="locentis-api",
        region="IN",
        version="1.0.0",
        storage_backend="postgis" if pg_enabled else "sqlite",
        postgis_enabled=pg_enabled,
        ingested_cities=ingested_cities,
    )


@router.get(
    "/api/v1/spatial/coverage",
    response_model=SpatialCoverageResponse,
    tags=["Spatial"],
)
def spatial_coverage() -> SpatialCoverageResponse:
    """Return pilot city ingestion counts and Geofabrik PostGIS readiness."""
    pg_enabled = is_postgis_enabled()
    city_counts = get_ingested_city_stats() if pg_enabled else {}
    worldpop_counts = get_worldpop_city_stats() if pg_enabled else {}

    pilot_coverage = [
        PilotCityCoverage(
            slug=city["slug"],
            name=city["name"],
            state=city["state"],
            ingested_poi_count=city_counts.get(city["slug"], 0),
            worldpop_cells=worldpop_counts.get(city["slug"], 0),
            geofabrik_url=city["geofabrik_url"],
            ready=bool(pg_enabled and city_counts.get(city["slug"], 0) > 0),
        )
        for city in list_pilot_cities()
    ]

    return SpatialCoverageResponse(
        storage_backend="postgis" if pg_enabled else "sqlite",
        postgis_enabled=pg_enabled,
        pilot_cities=pilot_coverage,
    )


@router.get(
    "/api/v1/spatial/category-profiles",
    response_model=Dict[BusinessCategory, CategoryProfileDetail],
    tags=["Spatial"],
)
def list_category_profiles() -> Dict[BusinessCategory, CategoryProfileDetail]:
    """Return category-specific scoring weights, distance decay rates, and clustering rules."""
    return get_category_profile_details()


@router.post("/api/v1/spatial/scan", response_model=SiteScanResponse, tags=["Spatial"])
async def scan_site_pois(payload: SiteScanRequest) -> SiteScanResponse:
    """Scan OpenStreetMap POIs around an Indian site pin using geodesic radius or delivery isochrone."""
    cache_hit, data_source, scan_data, catchment = await _resolve_scan_data(payload)
    location = LocationSummary(
        lat=payload.lat,
        lng=payload.lng,
        city_name=payload.city_name,
    )

    return SiteScanResponse(
        location=location,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        cache_hit=cache_hit,
        data_source=data_source,
        counts=scan_data["counts"],
        pois=scan_data["pois"],
        catchment=catchment,
    )


@router.post(
    "/api/v1/spatial/analyze",
    response_model=SiteAnalyzeResponse,
    tags=["Spatial"],
)
async def analyze_site(payload: SiteAnalyzeRequest) -> SiteAnalyzeResponse:
    """Scan POIs and compute explainable Locentis Viability Index and quadrant gaps."""
    cache_hit, data_source, scan_data, catchment = await _resolve_scan_data(payload)
    pop_metrics = PopulationMetrics(
        **estimate_catchment_population(
            lat=payload.lat,
            lng=payload.lng,
            radius_m=catchment.radius_m,
            area_sqkm=catchment.area_sqkm,
            polygon=catchment.polygon,
            city_name=payload.city_name,
        )
    )
    scoring = score_site(
        lat=payload.lat,
        lng=payload.lng,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        pois=scan_data["pois"],
        city_name=payload.city_name,
        weights=payload.weights,
        service_mode=payload.service_mode,
        effective_radius_m=catchment.radius_m,
        population=pop_metrics,
        area_sqkm=catchment.area_sqkm,
        polygon=catchment.polygon,
        user_rent_inr_sqft=payload.user_rent_inr_sqft,
    )

    return SiteAnalyzeResponse(
        location=LocationSummary(
            lat=payload.lat,
            lng=payload.lng,
            city_name=payload.city_name,
        ),
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        cache_hit=cache_hit,
        data_source=data_source,
        counts=scan_data["counts"],
        pois=scan_data["pois"],
        catchment=catchment,
        scoring=scoring,
    )


@router.post(
    "/api/v1/spatial/rescore",
    response_model=SiteAnalyzeResponse,
    tags=["Spatial"],
)
async def rescore_site(payload: SiteRescoreRequest) -> SiteAnalyzeResponse:
    """Recompute LVI scoring instantaneously using supplied POIs, PostGIS, or SQLite cache."""
    if payload.service_mode == "delivery":
        iso = await get_delivery_isochrone(
            lat=payload.lat,
            lng=payload.lng,
            travel_time_min=payload.travel_time_min,
        )
        catchment = CatchmentInfo(
            mode="delivery",
            radius_m=int(iso["effective_radius_m"]),
            travel_time_min=payload.travel_time_min,
            provider=iso["provider"],
            area_sqkm=float(iso["area_sqkm"]),
            polygon=iso["polygon"],
        )
    else:
        iso = None
        catchment = CatchmentInfo(
            mode="walk_in",
            radius_m=payload.radius_m,
            travel_time_min=None,
            provider="geodesic-radius",
            area_sqkm=round(math.pi * (payload.radius_m / 1000.0) ** 2, 2),
            polygon=None,
        )

    if payload.pois is not None:
        pois_dict = payload.pois.model_dump()
        comp_count = len(pois_dict["competitors"])
        anchor_count = len(pois_dict["demand_anchors"])
        syn_count = len(pois_dict["complementary"])
        counts_dict = POICounts(
            competitors=comp_count,
            demand_anchors=anchor_count,
            complementary=syn_count,
            total=comp_count + anchor_count + syn_count,
        )
        data_source = "rescore-client-pois"
    else:
        if is_postgis_enabled():
            pg_pois = (
                query_postgis_pois_in_polygon(
                    lat=payload.lat,
                    lng=payload.lng,
                    polygon_geojson=iso["polygon"],
                    business_category=payload.business_category,
                )
                if payload.service_mode == "delivery" and iso is not None
                else query_postgis_pois(
                    lat=payload.lat,
                    lng=payload.lng,
                    radius_m=payload.radius_m,
                    business_category=payload.business_category,
                )
            )
        else:
            pg_pois = None

        if pg_pois is not None:
            summarized = _summarize_buckets(pg_pois)
            pois_dict = summarized["pois"]
            counts_dict = summarized["counts"]
            data_source = "postgis-geofabrik"
        else:
            cache_key = build_cache_key(
                lat=payload.lat,
                lng=payload.lng,
                radius_m=catchment.radius_m,
                business_category=payload.business_category,
                service_mode=payload.service_mode,
                travel_time_min=payload.travel_time_min,
            )
            cached = get_cached_scan(cache_key)
            if cached is None:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "error": "scan_not_cached",
                        "message": (
                            "No cached spatial scan found for these coordinates. "
                            "Call /api/v1/spatial/analyze first or pass pois."
                        ),
                    },
                )
            pois_dict = cached["pois"]
            counts_dict = cached["counts"]
            data_source = "sqlite-cache"

    pop_metrics = PopulationMetrics(
        **estimate_catchment_population(
            lat=payload.lat,
            lng=payload.lng,
            radius_m=catchment.radius_m,
            area_sqkm=catchment.area_sqkm,
            polygon=catchment.polygon,
            city_name=payload.city_name,
        )
    )
    scoring = score_site(
        lat=payload.lat,
        lng=payload.lng,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        pois=pois_dict,
        city_name=payload.city_name,
        weights=payload.weights,
        service_mode=payload.service_mode,
        effective_radius_m=catchment.radius_m,
        population=pop_metrics,
        area_sqkm=catchment.area_sqkm,
        polygon=catchment.polygon,
        user_rent_inr_sqft=payload.user_rent_inr_sqft,
    )

    return SiteAnalyzeResponse(
        location=LocationSummary(
            lat=payload.lat,
            lng=payload.lng,
            city_name=payload.city_name,
        ),
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        cache_hit=True,
        data_source=data_source,
        counts=counts_dict,
        pois=pois_dict,
        catchment=catchment,
        scoring=scoring,
    )
