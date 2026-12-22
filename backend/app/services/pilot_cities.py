from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

BBox = Tuple[float, float, float, float]

PILOT_CITIES: Dict[str, Dict[str, Any]] = {
    "lucknow": {
        "slug": "lucknow",
        "name": "Lucknow",
        "state": "Uttar Pradesh",
        "bbox": (26.70, 80.78, 27.02, 81.12),
        "center": (26.8467, 80.9462),
        "geofabrik_url": "https://download.geofabrik.de/asia/india/central-zone-latest.osm.pbf",
    },
    "jaipur": {
        "slug": "jaipur",
        "name": "Jaipur",
        "state": "Rajasthan",
        "bbox": (26.75, 75.65, 27.05, 75.95),
        "center": (26.9124, 75.7873),
        "geofabrik_url": "https://download.geofabrik.de/asia/india/northern-zone-latest.osm.pbf",
    },
}


def is_point_in_bbox(lat: float, lng: float, bbox: BBox) -> bool:
    """Return True when (lat, lng) lies within inclusive (min_lat, min_lng, max_lat, max_lng)."""
    min_lat, min_lng, max_lat, max_lng = bbox
    return min_lat <= lat <= max_lat and min_lng <= lng <= max_lng


def get_pilot_city_for_coords(lat: float, lng: float) -> Optional[Dict[str, Any]]:
    """Return matching pilot city metadata if (lat, lng) lies inside a pilot bounding box."""
    for city in PILOT_CITIES.values():
        if is_point_in_bbox(lat, lng, city["bbox"]):
            return city
    return None


def list_pilot_cities() -> List[Dict[str, Any]]:
    """Return configured pilot city definitions in canonical order."""
    return list(PILOT_CITIES.values())
