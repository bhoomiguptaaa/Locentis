from __future__ import annotations

import math
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.services.overpass_service import haversine_distance_m

DEFAULT_VALHALLA_URL = "https://valhalla1.openstreetmap.de/isochrone"
ISOCHRONE_TIMEOUT_SECONDS = 8.0
DEFAULT_TWOWHEELER_SPEED_KMH = 16.0
EARTH_RADIUS_M = 6371000.0
REQUEST_HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Locentis/1.0 (business-location-intelligence)",
}

_ISOCHRONE_CACHE_LOCK = threading.Lock()
_ISOCHRONE_CACHE: Dict[Tuple[Any, ...], Dict[str, Any]] = {}


def reset_isochrone_cache() -> None:
    """Clear the in-memory travel-time isochrone cache (primarily for tests)."""
    with _ISOCHRONE_CACHE_LOCK:
        _ISOCHRONE_CACHE.clear()


def _ring_area_sqkm(ring: List[List[float]]) -> float:
    if len(ring) < 3:
        return 0.0

    mean_lat = sum(float(pt[1]) for pt in ring) / len(ring)
    cos_lat = max(0.1, math.cos(math.radians(mean_lat)))
    meters_per_deg_lng = 111320.0 * cos_lat
    meters_per_deg_lat = 110574.0

    projected = [
        (float(pt[0]) * meters_per_deg_lng, float(pt[1]) * meters_per_deg_lat)
        for pt in ring
    ]
    area_sq_m = 0.0
    n = len(projected)
    for i in range(n):
        x1, y1 = projected[i]
        x2, y2 = projected[(i + 1) % n]
        area_sq_m += (x1 * y2) - (x2 * y1)

    return abs(area_sq_m) * 0.5 / 1_000_000.0


def _single_polygon_area_sqkm(coords: List[Any]) -> float:
    if not coords:
        return 0.0
    outer = _ring_area_sqkm(coords[0])
    holes = sum(_ring_area_sqkm(hole) for hole in coords[1:])
    return max(0.0, outer - holes)


def compute_polygon_area_sqkm(polygon: Dict[str, Any]) -> float:
    """Compute approximate area in sq.km for a GeoJSON Polygon or MultiPolygon."""
    geom_type = polygon.get("type")
    coords = polygon.get("coordinates")
    if not isinstance(coords, list) or not coords:
        return 0.0

    if geom_type == "Polygon":
        return round(_single_polygon_area_sqkm(coords), 2)
    if geom_type == "MultiPolygon":
        total = sum(_single_polygon_area_sqkm(poly_coords) for poly_coords in coords)
        return round(total, 2)
    return 0.0


def _point_in_ring(lng: float, lat: float, ring: List[List[float]]) -> bool:
    if len(ring) < 3:
        return False

    inside = False
    n = len(ring)
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[(i + 1) % n][0]), float(ring[(i + 1) % n][1])
        intersects = ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / (yj - yi) + xi
        )
        if intersects:
            inside = not inside
    return inside


def _point_in_single_polygon(lng: float, lat: float, coords: List[Any]) -> bool:
    if not coords or not _point_in_ring(lng, lat, coords[0]):
        return False
    for hole in coords[1:]:
        if _point_in_ring(lng, lat, hole):
            return False
    return True


def point_in_geojson_polygon(
    lng: float,
    lat: float,
    polygon: Dict[str, Any],
) -> bool:
    """Return True if (lng, lat) lies inside a GeoJSON Polygon or MultiPolygon."""
    geom_type = polygon.get("type")
    coords = polygon.get("coordinates")
    if not isinstance(coords, list) or not coords:
        return False

    if geom_type == "Polygon":
        return _point_in_single_polygon(lng, lat, coords)
    if geom_type == "MultiPolygon":
        return any(_point_in_single_polygon(lng, lat, poly) for poly in coords)
    return False


def _extract_polygon_vertices(polygon: Dict[str, Any]) -> List[Tuple[float, float]]:
    vertices: List[Tuple[float, float]] = []
    geom_type = polygon.get("type")
    coords = polygon.get("coordinates")
    if not isinstance(coords, list):
        return vertices

    if geom_type == "Polygon":
        for ring in coords:
            if isinstance(ring, list):
                for pt in ring:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        vertices.append((float(pt[0]), float(pt[1])))
    elif geom_type == "MultiPolygon":
        for poly in coords:
            if isinstance(poly, list):
                for ring in poly:
                    if isinstance(ring, list):
                        for pt in ring:
                            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                                vertices.append((float(pt[0]), float(pt[1])))
    return vertices


def build_fallback_isochrone(
    lat: float,
    lng: float,
    travel_time_min: int = 15,
    vertices: int = 32,
) -> Dict[str, Any]:
    """Generate a deterministic 32-vertex road-calibrated fallback GeoJSON Polygon."""
    lat_rad = math.radians(lat)
    lng_rad = math.radians(lng)
    base_radius_m = (DEFAULT_TWOWHEELER_SPEED_KMH * 1000.0 / 60.0) * float(
        travel_time_min
    ) * 0.50

    ring: List[List[float]] = []
    for i in range(vertices):
        bearing = (2.0 * math.pi * i) / vertices
        # Subtle arterial elongation so fallback polygon reflects directional corridors
        radial_factor = (
            1.0
            + 0.14 * math.cos(2.0 * bearing + 0.4)
            + 0.07 * math.sin(4.0 * bearing)
        )
        angular_distance = (base_radius_m * radial_factor) / EARTH_RADIUS_M
        dest_lat = math.asin(
            math.sin(lat_rad) * math.cos(angular_distance)
            + math.cos(lat_rad) * math.sin(angular_distance) * math.cos(bearing)
        )
        dest_lng = lng_rad + math.atan2(
            math.sin(bearing) * math.sin(angular_distance) * math.cos(lat_rad),
            math.cos(angular_distance) - math.sin(lat_rad) * math.sin(dest_lat),
        )
        ring.append(
            [
                round(math.degrees(dest_lng), 6),
                round(math.degrees(dest_lat), 6),
            ]
        )

    if ring:
        ring.append(list(ring[0]))

    return {"type": "Polygon", "coordinates": [ring]}


def _normalize_isochrone_payload(
    *,
    provider: str,
    travel_time_min: int,
    origin_lat: float,
    origin_lng: float,
    polygon: Dict[str, Any],
) -> Dict[str, Any]:
    area_sqkm = compute_polygon_area_sqkm(polygon)
    effective_radius_m = max(
        400,
        int(round(math.sqrt(max(0.01, area_sqkm) * 1_000_000.0 / math.pi))),
    )
    vertices = _extract_polygon_vertices(polygon)
    if vertices:
        max_dist = max(
            haversine_distance_m(origin_lat, origin_lng, v_lat, v_lng)
            for v_lng, v_lat in vertices
        )
        max_radius_m = max(effective_radius_m, int(math.ceil(max_dist)))
    else:
        max_radius_m = effective_radius_m

    return {
        "provider": provider,
        "travel_time_min": int(travel_time_min),
        "area_sqkm": area_sqkm,
        "effective_radius_m": effective_radius_m,
        "max_radius_m": max_radius_m,
        "polygon": polygon,
    }


def _extract_valid_geometry(payload: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return None
    features = payload.get("features")
    if not isinstance(features, list) or not features:
        return None
    geom = features[0].get("geometry") if isinstance(features[0], dict) else None
    if not isinstance(geom, dict):
        return None
    if geom.get("type") not in ("Polygon", "MultiPolygon"):
        return None
    coords = geom.get("coordinates")
    if not isinstance(coords, list) or not coords:
        return None
    return geom


async def _query_openrouteservice(
    client: httpx.AsyncClient,
    *,
    lat: float,
    lng: float,
    travel_time_min: int,
    api_key: str,
) -> Optional[Dict[str, Any]]:
    response = await client.post(
        "https://api.openrouteservice.org/v2/isochrones/driving-car",
        headers={**REQUEST_HEADERS, "Authorization": api_key},
        json={"locations": [[lng, lat]], "range": [int(travel_time_min) * 60]},
    )
    response.raise_for_status()
    return _extract_valid_geometry(response.json())


async def _query_valhalla(
    client: httpx.AsyncClient,
    *,
    lat: float,
    lng: float,
    travel_time_min: int,
    costing: str,
    valhalla_url: str,
) -> Optional[Dict[str, Any]]:
    response = await client.post(
        valhalla_url,
        headers=REQUEST_HEADERS,
        json={
            "locations": [{"lat": lat, "lon": lng}],
            "costing": costing,
            "contours": [{"time": int(travel_time_min)}],
            "polygons": True,
        },
    )
    response.raise_for_status()
    return _extract_valid_geometry(response.json())


async def get_delivery_isochrone(
    lat: float,
    lng: float,
    travel_time_min: int = 15,
    costing: str = "motor_scooter",
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Resolve a delivery travel-time GeoJSON polygon via ORS, Valhalla, or deterministic fallback."""
    provider_pref = (
        os.getenv("ISOCHRONE_PROVIDER", "auto").strip().lower() or "auto"
    )
    valhalla_url = (
        os.getenv("VALHALLA_URL", DEFAULT_VALHALLA_URL).strip()
        or DEFAULT_VALHALLA_URL
    )
    ors_key = os.getenv("ORS_API_KEY", "").strip()
    if ors_key.lower().startswith("your_"):
        ors_key = ""

    cache_key = (
        round(float(lat), 3),
        round(float(lng), 3),
        int(travel_time_min),
        costing,
        provider_pref,
        bool(ors_key),
        valhalla_url,
    )
    with _ISOCHRONE_CACHE_LOCK:
        cached = _ISOCHRONE_CACHE.get(cache_key)
        if cached is not None:
            return cached

    resolved_provider: Optional[str] = None
    resolved_geom: Optional[Dict[str, Any]] = None

    async def _attempt_external(http_client: httpx.AsyncClient) -> None:
        nonlocal resolved_provider, resolved_geom

        try_ors = (provider_pref == "openrouteservice" and bool(ors_key)) or (
            provider_pref == "auto" and bool(ors_key)
        )
        if try_ors:
            try:
                geom = await _query_openrouteservice(
                    http_client,
                    lat=lat,
                    lng=lng,
                    travel_time_min=travel_time_min,
                    api_key=ors_key,
                )
                if geom is not None:
                    resolved_provider = "openrouteservice"
                    resolved_geom = geom
                    return
            except (httpx.HTTPError, ValueError):
                pass

        try_valhalla = provider_pref in ("auto", "valhalla")
        if try_valhalla:
            try:
                geom = await _query_valhalla(
                    http_client,
                    lat=lat,
                    lng=lng,
                    travel_time_min=travel_time_min,
                    costing=costing,
                    valhalla_url=valhalla_url,
                )
                if geom is not None:
                    resolved_provider = "valhalla"
                    resolved_geom = geom
                    return
            except (httpx.HTTPError, ValueError):
                pass

    if provider_pref != "fallback":
        if client is not None:
            await _attempt_external(client)
        else:
            async with httpx.AsyncClient(
                timeout=ISOCHRONE_TIMEOUT_SECONDS
            ) as managed_client:
                await _attempt_external(managed_client)

    if resolved_geom is None or resolved_provider is None:
        resolved_provider = "estimated-road-isochrone"
        resolved_geom = build_fallback_isochrone(
            lat=lat,
            lng=lng,
            travel_time_min=travel_time_min,
        )

    normalized = _normalize_isochrone_payload(
        provider=resolved_provider,
        travel_time_min=travel_time_min,
        origin_lat=lat,
        origin_lng=lng,
        polygon=resolved_geom,
    )

    with _ISOCHRONE_CACHE_LOCK:
        _ISOCHRONE_CACHE[cache_key] = normalized

    return normalized
