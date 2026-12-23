from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.db.postgis_store import (
    is_postgis_enabled,
    query_worldpop_in_polygon,
    query_worldpop_in_radius,
)
from app.services.isochrone_service import point_in_geojson_polygon
from app.services.overpass_service import haversine_distance_m
from app.services.pilot_cities import get_pilot_city_for_coords

DEFAULT_WORLDPOP_SNAPSHOT_DIR = (
    Path(__file__).resolve().parents[2] / "data" / "worldpop_snapshots"
)
DEFAULT_DATASET_YEAR = 2020

INDIAN_URBAN_DENSITY_BASELINES: Dict[str, int] = {
    "mumbai": 21500,
    "new delhi": 16800,
    "delhi": 16800,
    "kolkata": 18500,
    "chennai": 15200,
    "bengaluru": 14800,
    "bangalore": 14800,
    "hyderabad": 13800,
    "lucknow": 13200,
    "jaipur": 12500,
    "pune": 12200,
    "ahmedabad": 11800,
    "surat": 11500,
    "gurugram": 10800,
    "gurgaon": 10800,
    "noida": 10600,
    "chandigarh": 10200,
    "indore": 10400,
    "kochi": 9800,
}

_SNAPSHOT_LOCK = threading.Lock()
_SNAPSHOT_CACHE: Dict[str, List[Dict[str, Any]]] = {}


def reset_worldpop_snapshot_cache() -> None:
    """Clear the cached pilot WorldPop JSON grids (primarily for tests)."""
    with _SNAPSHOT_LOCK:
        _SNAPSHOT_CACHE.clear()


def classify_density_tier(density_per_sqkm: int) -> str:
    """Classify Indian urban density (people/km^2) into qualitative density tiers."""
    if density_per_sqkm >= 20000:
        return "very_high"
    if density_per_sqkm >= 11000:
        return "high"
    if density_per_sqkm >= 4500:
        return "moderate"
    return "low"


def _load_pilot_snapshot_cells(city_slug: str) -> List[Dict[str, Any]]:
    slug = city_slug.strip().lower()
    with _SNAPSHOT_LOCK:
        cached = _SNAPSHOT_CACHE.get(slug)
        if cached is not None:
            return cached

    snapshot_path = DEFAULT_WORLDPOP_SNAPSHOT_DIR / f"{slug}.json"
    if not snapshot_path.exists():
        return []

    raw = json.loads(snapshot_path.read_text(encoding="utf-8"))
    cells = raw if isinstance(raw, list) else []
    with _SNAPSHOT_LOCK:
        _SNAPSHOT_CACHE[slug] = cells
    return cells


def _aggregate_cells_locally(
    cells: List[Dict[str, Any]],
    *,
    lat: float,
    lng: float,
    radius_m: int,
    polygon: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    total_pop = 0.0
    sampled_area = 0.0
    cells_sampled = 0

    for cell in cells:
        c_lat = float(cell["lat"])
        c_lng = float(cell["lng"])
        if polygon is not None:
            inside = point_in_geojson_polygon(c_lng, c_lat, polygon)
        else:
            inside = haversine_distance_m(lat, lng, c_lat, c_lng) <= float(radius_m)

        if inside:
            total_pop += float(cell["population"])
            sampled_area += float(cell.get("cell_area_sqkm", 1.0))
            cells_sampled += 1

    return {
        "total_population": total_pop,
        "sampled_area_sqkm": sampled_area,
        "cells_sampled": cells_sampled,
    }


def _build_metrics_from_aggregate(
    *,
    total_population: float,
    sampled_area_sqkm: float,
    cells_sampled: int,
    area_sqkm: float,
    source: str,
) -> Dict[str, Any]:
    density = int(round(total_population / max(0.01, sampled_area_sqkm)))
    effective_area = max(0.05, float(area_sqkm))
    estimated_population = int(round(density * effective_area))
    return {
        "estimated_population": estimated_population,
        "density_per_sqkm": density,
        "density_tier": classify_density_tier(density),
        "cells_sampled": int(cells_sampled),
        "dataset_year": DEFAULT_DATASET_YEAR,
        "source": source,
    }


def estimate_catchment_population(
    lat: float,
    lng: float,
    radius_m: int,
    area_sqkm: float,
    polygon: Optional[Dict[str, Any]] = None,
    city_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Estimate headcount & population density within a walk-in or delivery catchment."""
    # 1. PostGIS live raster grid cells (when DATABASE_URL is configured)
    if is_postgis_enabled():
        agg = (
            query_worldpop_in_polygon(polygon)
            if polygon is not None
            else query_worldpop_in_radius(lat=lat, lng=lng, radius_m=radius_m)
        )
        if agg["cells_sampled"] > 0 and agg["sampled_area_sqkm"] > 0.0:
            return _build_metrics_from_aggregate(
                total_population=agg["total_population"],
                sampled_area_sqkm=agg["sampled_area_sqkm"],
                cells_sampled=agg["cells_sampled"],
                area_sqkm=area_sqkm,
                source="worldpop-postgis",
            )

    # 2. Local curated WorldPop ~1km grid snapshot for pilot cities (SQLite/offline mode)
    pilot_city = get_pilot_city_for_coords(lat, lng)
    if pilot_city is not None:
        cells = _load_pilot_snapshot_cells(pilot_city["slug"])
        if cells:
            local_agg = _aggregate_cells_locally(
                cells,
                lat=lat,
                lng=lng,
                radius_m=radius_m,
                polygon=polygon,
            )
            if (
                local_agg["cells_sampled"] > 0
                and local_agg["sampled_area_sqkm"] > 0.0
            ):
                return _build_metrics_from_aggregate(
                    total_population=local_agg["total_population"],
                    sampled_area_sqkm=local_agg["sampled_area_sqkm"],
                    cells_sampled=local_agg["cells_sampled"],
                    area_sqkm=area_sqkm,
                    source="worldpop-pilot-grid",
                )

    # 3. Clean urban density fallback for non-pilot or unseeded coordinates
    normalized_city = (city_name or "").strip().lower()
    baseline_density = INDIAN_URBAN_DENSITY_BASELINES.get(normalized_city, 9500)
    effective_area = max(0.05, float(area_sqkm))
    estimated_population = int(round(baseline_density * effective_area))
    return {
        "estimated_population": estimated_population,
        "density_per_sqkm": baseline_density,
        "density_tier": classify_density_tier(baseline_density),
        "cells_sampled": 0,
        "dataset_year": DEFAULT_DATASET_YEAR,
        "source": "urban-density-estimate",
    }
