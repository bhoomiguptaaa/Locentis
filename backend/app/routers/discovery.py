from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.models.discovery_schemas import (
    DiscoveryCoverageResponse,
    DiscoverySearchRequest,
    DiscoverySearchResponse,
    HexGridFeatureCollection,
    PilotCitySlug,
    ShortlistHexRequest,
)
from app.models.schemas import BusinessCategory, SavedSiteDetail, ServiceMode
from app.services.discovery_service import (
    build_hex_grid_geojson,
    get_discovery_coverage,
    search_top_areas,
    shortlist_discovered_hex,
)

router = APIRouter(tags=["Discovery"])


@router.post(
    "/api/v1/discovery/search",
    response_model=DiscoverySearchResponse,
)
def post_discovery_search(payload: DiscoverySearchRequest) -> DiscoverySearchResponse:
    """Rank top viable H3 micro-markets in a pilot city under budget constraints."""
    return search_top_areas(payload)


@router.get(
    "/api/v1/discovery/hex-grid",
    response_model=HexGridFeatureCollection,
)
def get_discovery_hex_grid(
    city_slug: PilotCitySlug = Query(...),
    business_category: BusinessCategory = Query(...),
    service_mode: Optional[ServiceMode] = Query(default=None),
    max_monthly_rent_inr: Optional[float] = Query(default=None, gt=0, le=5_000_000),
    max_setup_capex_inr: Optional[float] = Query(default=None, gt=0, le=50_000_000),
    area_sqft: Optional[int] = Query(default=None, ge=100, le=20_000),
) -> HexGridFeatureCollection:
    """Return GeoJSON FeatureCollection of all city H3 hexes aligned with Top-10 search."""
    return build_hex_grid_geojson(
        city_slug=city_slug,
        business_category=business_category,
        service_mode=service_mode,
        max_monthly_rent_inr=max_monthly_rent_inr,
        max_setup_capex_inr=max_setup_capex_inr,
        area_sqft=area_sqft,
    )


@router.post(
    "/api/v1/discovery/shortlist-hex",
    response_model=SavedSiteDetail,
    status_code=status.HTTP_201_CREATED,
)
def post_shortlist_hex(payload: ShortlistHexRequest) -> SavedSiteDetail:
    """Directly shortlist a discovered H3 hex with zero map clicks or Overpass calls."""
    try:
        return shortlist_discovered_hex(payload)
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "hex_not_found",
                "message": str(exc),
            },
        ) from exc


@router.get(
    "/api/v1/discovery/coverage",
    response_model=DiscoveryCoverageResponse,
)
def get_discovery_coverage_endpoint() -> DiscoveryCoverageResponse:
    """Return H3 precomputation coverage telemetry for supported discovery cities."""
    return get_discovery_coverage()
