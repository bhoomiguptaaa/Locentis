from __future__ import annotations

from typing import Any, Dict, Tuple

from fastapi import APIRouter, HTTPException

from app.db.postgis_store import (
    get_ingested_city_stats,
    has_ingested_city,
    is_postgis_enabled,
    query_postgis_pois,
)
from app.db.spatial_cache import build_cache_key, get_cached_scan, save_cached_scan
from app.models.schemas import (
    HealthResponse,
    LocationSummary,
    POICounts,
    PilotCityCoverage,
    SiteAnalyzeRequest,
    SiteAnalyzeResponse,
    SiteRescoreRequest,
    SiteScanRequest,
    SiteScanResponse,
    SpatialCoverageResponse,
)
from app.services.overpass_service import (
    OverpassUnavailableError,
    fetch_spatial_pois,
)
from app.services.pilot_cities import (
    get_pilot_city_for_coords,
    list_pilot_cities,
)
from app.services.scoring_service import score_site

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


async def _resolve_scan_data(
    payload: SiteScanRequest,
) -> Tuple[bool, str, Dict[str, Any]]:
    """Resolve POIs via PostGIS-first routing (when enabled) before cache -> Overpass."""
    if is_postgis_enabled():
        pg_pois = query_postgis_pois(
            lat=payload.lat,
            lng=payload.lng,
            radius_m=payload.radius_m,
            business_category=payload.business_category,
        )
        if pg_pois is not None:
            return True, "postgis-geofabrik", _summarize_buckets(pg_pois)

        pilot_city = get_pilot_city_for_coords(payload.lat, payload.lng)
        if pilot_city is not None and has_ingested_city(pilot_city["slug"]):
            empty_buckets = {
                "competitors": [],
                "demand_anchors": [],
                "complementary": [],
            }
            return True, "postgis-geofabrik", _summarize_buckets(empty_buckets)

    cache_key = build_cache_key(
        lat=payload.lat,
        lng=payload.lng,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
    )

    cached = get_cached_scan(cache_key)
    if cached is not None:
        return True, "sqlite-cache", cached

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
    return False, "openstreetmap-overpass", fresh_result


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

    pilot_coverage = [
        PilotCityCoverage(
            slug=city["slug"],
            name=city["name"],
            state=city["state"],
            ingested_poi_count=city_counts.get(city["slug"], 0),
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


@router.post("/api/v1/spatial/scan", response_model=SiteScanResponse, tags=["Spatial"])
async def scan_site_pois(payload: SiteScanRequest) -> SiteScanResponse:
    """Scan OpenStreetMap POIs around an Indian site pin using SQLite spatial caching."""
    cache_hit, data_source, scan_data = await _resolve_scan_data(payload)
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
    )


@router.post(
    "/api/v1/spatial/analyze",
    response_model=SiteAnalyzeResponse,
    tags=["Spatial"],
)
async def analyze_site(payload: SiteAnalyzeRequest) -> SiteAnalyzeResponse:
    """Scan POIs and compute explainable Locentis Viability Index and quadrant gaps."""
    cache_hit, data_source, scan_data = await _resolve_scan_data(payload)
    scoring = score_site(
        lat=payload.lat,
        lng=payload.lng,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        pois=scan_data["pois"],
        city_name=payload.city_name,
        weights=payload.weights,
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
        scoring=scoring,
    )


@router.post(
    "/api/v1/spatial/rescore",
    response_model=SiteAnalyzeResponse,
    tags=["Spatial"],
)
def rescore_site(payload: SiteRescoreRequest) -> SiteAnalyzeResponse:
    """Recompute LVI scoring instantaneously using supplied POIs or SQLite cache."""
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
        pg_pois = (
            query_postgis_pois(
                lat=payload.lat,
                lng=payload.lng,
                radius_m=payload.radius_m,
                business_category=payload.business_category,
            )
            if is_postgis_enabled()
            else None
        )
        if pg_pois is not None:
            summarized = _summarize_buckets(pg_pois)
            pois_dict = summarized["pois"]
            counts_dict = summarized["counts"]
            data_source = "postgis-geofabrik"
        else:
            cache_key = build_cache_key(
                lat=payload.lat,
                lng=payload.lng,
                radius_m=payload.radius_m,
                business_category=payload.business_category,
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

    scoring = score_site(
        lat=payload.lat,
        lng=payload.lng,
        radius_m=payload.radius_m,
        business_category=payload.business_category,
        pois=pois_dict,
        city_name=payload.city_name,
        weights=payload.weights,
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
        scoring=scoring,
    )
