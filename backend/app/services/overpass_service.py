from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import httpx

OVERPASS_ENDPOINTS = (
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
)
OVERPASS_TIMEOUT_SECONDS = 12.0
OVERPASS_HEADERS = {
    "User-Agent": "Locentis/1.0 (business-location-intelligence)",
    "Accept": "application/json",
}
EARTH_RADIUS_M = 6371000.0

TagRule = Tuple[str, Set[str]]

# Shared foot-traffic generators across all Indian urban categories
DEMAND_ANCHOR_RULES: Tuple[TagRule, ...] = (
    ("railway", {"station", "subway_entrance", "halt", "tram_stop"}),
    ("public_transport", {"station", "platform"}),
    (
        "amenity",
        {"bus_station", "university", "college", "hospital", "clinic", "marketplace"},
    ),
    ("shop", {"mall", "department_store"}),
    ("office", {"it", "company", "coworking", "government"}),
    ("landuse", {"commercial"}),
)

# Declarative OSM tag mappings per business_category
CATEGORY_TAG_SPECS: Dict[str, Dict[str, Tuple[TagRule, ...]]] = {
    "cafe_fnb": {
        "competitors": (
            ("amenity", {"cafe", "restaurant", "fast_food", "bakery", "ice_cream"}),
            ("shop", {"bakery", "coffee", "tea", "confectionery"}),
        ),
        "complementary": (
            ("amenity", {"cinema", "library", "theatre", "bank"}),
            ("shop", {"books", "clothes", "boutique", "electronics"}),
            ("leisure", {"park", "fitness_centre"}),
        ),
    },
    "cloud_kitchen": {
        "competitors": (
            ("amenity", {"fast_food", "restaurant", "cafe", "food_court"}),
        ),
        "demand_anchors": (
            ("building", {"apartments", "residential", "dormitory", "commercial"}),
            ("landuse", {"residential", "commercial"}),
            ("amenity", {"university", "college", "hospital"}),
            ("office", {"*"}),
        ),
        "complementary": (
            ("shop", {"supermarket", "convenience", "greengrocer"}),
            ("amenity", {"marketplace", "fuel"}),
        ),
    },
    "retail": {
        "competitors": (
            (
                "shop",
                {
                    "clothes",
                    "boutique",
                    "shoes",
                    "jewelry",
                    "cosmetics",
                    "electronics",
                    "variety_store",
                },
            ),
        ),
        "complementary": (
            ("amenity", {"cafe", "restaurant", "bank", "atm", "parking"}),
            ("shop", {"hairdresser", "beauty", "optician", "books"}),
        ),
    },
    "tech_coworking": {
        "competitors": (
            ("office", {"coworking"}),
            ("amenity", {"coworking_space", "internet_cafe"}),
        ),
        "complementary": (
            ("amenity", {"cafe", "fast_food", "restaurant", "bank", "atm"}),
            ("shop", {"copyshop", "stationery", "mobile_phone"}),
            ("leisure", {"fitness_centre"}),
        ),
    },
    "health_wellness": {
        "competitors": (
            ("leisure", {"fitness_centre", "sports_centre", "yoga"}),
            ("amenity", {"pharmacy", "dentist", "doctors"}),
            ("shop", {"health_food", "nutrition_supplements", "beauty"}),
        ),
        "complementary": (
            ("amenity", {"cafe", "juice_bar"}),
            ("shop", {"supermarket", "greengrocer", "sports"}),
            ("leisure", {"park"}),
        ),
    },
    "quick_commerce": {
        "competitors": (
            ("shop", {"convenience", "supermarket", "greengrocer", "general"}),
            ("amenity", {"marketplace"}),
        ),
        "complementary": (
            ("amenity", {"pharmacy", "fuel", "parcel_locker"}),
            ("building", {"apartments", "residential"}),
            ("landuse", {"residential"}),
        ),
    },
}


class OverpassUnavailableError(Exception):
    """Raised when all OpenStreetMap Overpass mirrors fail or return invalid responses."""


def haversine_distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute exact great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(EARTH_RADIUS_M * c, 1)


def _merge_tag_rules(rules: Iterable[TagRule]) -> Dict[str, Set[str]]:
    merged: Dict[str, Set[str]] = {}
    for key, values in rules:
        if key not in merged:
            merged[key] = set()
        merged[key].update(values)
    return merged


def build_overpass_query(
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
) -> str:
    """Build a single Overpass QL union query covering competitors, anchors, and complementary POIs."""
    spec = CATEGORY_TAG_SPECS[business_category]
    anchor_rules = spec.get("demand_anchors", DEMAND_ANCHOR_RULES)
    combined_rules = _merge_tag_rules(
        list(spec["competitors"]) + list(anchor_rules) + list(spec["complementary"])
    )

    clauses = []
    for tag_key, tag_values in sorted(combined_rules.items()):
        if "*" in tag_values:
            clauses.append(f'  nwr["{tag_key}"](around:{radius_m},{lat},{lng});')
        else:
            regex = "|".join(sorted(tag_values))
            clauses.append(
                f'  nwr["{tag_key}"~"^({regex})$"](around:{radius_m},{lat},{lng});'
            )

    body = "\n".join(clauses)
    return f"[out:json][timeout:12];\n(\n{body}\n);\nout center tags;"


def _matches_rules(tags: Dict[str, Any], rules: Tuple[TagRule, ...]) -> Optional[str]:
    for key, valid_values in rules:
        raw_value = tags.get(key)
        if isinstance(raw_value, str):
            cleaned = raw_value.strip()
            if cleaned and ("*" in valid_values or cleaned in valid_values):
                return f"{key}:{cleaned}"
    return None


def classify_osm_tags(
    tags: Dict[str, Any],
    business_category: str,
) -> Optional[Tuple[str, str]]:
    """Classify an OSM tag dictionary into (bucket, osm_type) prioritizing competitors."""
    spec = CATEGORY_TAG_SPECS[business_category]
    anchor_rules = spec.get("demand_anchors", DEMAND_ANCHOR_RULES)

    comp_match = _matches_rules(tags, spec["competitors"])
    if comp_match:
        return ("competitors", comp_match)

    anchor_match = _matches_rules(tags, anchor_rules)
    if anchor_match:
        return ("demand_anchors", anchor_match)

    complementary_match = _matches_rules(tags, spec["complementary"])
    if complementary_match:
        return ("complementary", complementary_match)

    return None


def classify_element(
    tags: Dict[str, Any],
    business_category: str,
) -> Optional[Tuple[str, str]]:
    """Backward-compatible wrapper around classify_osm_tags for Overpass elements."""
    return classify_osm_tags(tags, business_category)


def _extract_coordinates(element: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    if "lat" in element and "lon" in element:
        return (float(element["lat"]), float(element["lon"]))

    center = element.get("center")
    if isinstance(center, dict) and "lat" in center and "lon" in center:
        return (float(center["lat"]), float(center["lon"]))

    return None


def resolve_poi_name(tags: Dict[str, Any], osm_type: str) -> str:
    """Resolve a human-readable POI name from OSM tags or fallback to tag label."""
    for key in ("name", "name:en", "brand", "operator"):
        value = tags.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    raw_label = osm_type.split(":", 1)[-1].replace("_", " ").title()
    return f"Unnamed {raw_label}"


def _resolve_poi_name(tags: Dict[str, Any], osm_type: str) -> str:
    return resolve_poi_name(tags, osm_type)


def normalize_overpass_elements(
    elements: List[Dict[str, Any]],
    origin_lat: float,
    origin_lng: float,
    business_category: str,
) -> Dict[str, Any]:
    """Deduplicate, classify, compute Haversine distance, and sort OSM POIs by distance."""
    buckets: Dict[str, List[Dict[str, Any]]] = {
        "competitors": [],
        "demand_anchors": [],
        "complementary": [],
    }
    seen_ids: Set[str] = set()

    for element in elements:
        tags = element.get("tags")
        if not isinstance(tags, dict):
            continue

        classification = classify_osm_tags(tags, business_category)
        if classification is None:
            continue

        coords = _extract_coordinates(element)
        if coords is None:
            continue

        el_type = str(element.get("type", "node"))
        el_id = str(element.get("id", ""))
        poi_id = f"{el_type}/{el_id}"
        if poi_id in seen_ids:
            continue
        seen_ids.add(poi_id)

        poi_lat, poi_lng = coords
        bucket, osm_type = classification
        distance_m = haversine_distance_m(origin_lat, origin_lng, poi_lat, poi_lng)

        buckets[bucket].append(
            {
                "id": poi_id,
                "name": resolve_poi_name(tags, osm_type),
                "bucket": bucket,
                "osm_type": osm_type,
                "lat": round(poi_lat, 6),
                "lng": round(poi_lng, 6),
                "distance_m": distance_m,
            }
        )

    for items in buckets.values():
        items.sort(key=lambda poi: poi["distance_m"])

    counts = {
        "competitors": len(buckets["competitors"]),
        "demand_anchors": len(buckets["demand_anchors"]),
        "complementary": len(buckets["complementary"]),
    }
    counts["total"] = (
        counts["competitors"] + counts["demand_anchors"] + counts["complementary"]
    )

    return {"counts": counts, "pois": buckets}


async def fetch_spatial_pois(
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Query live OpenStreetMap Overpass mirrors and return normalized, bucketed POIs."""
    query = build_overpass_query(lat, lng, radius_m, business_category)

    async def _query_mirrors(http_client: httpx.AsyncClient) -> Dict[str, Any]:
        last_error: Optional[Exception] = None
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                response = await http_client.post(endpoint, data={"data": query})
                response.raise_for_status()
                payload = response.json()
                elements = payload.get("elements")
                if not isinstance(elements, list):
                    raise ValueError("Missing 'elements' list in Overpass response.")
                return normalize_overpass_elements(
                    elements,
                    origin_lat=lat,
                    origin_lng=lng,
                    business_category=business_category,
                )
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                continue

        raise OverpassUnavailableError(
            "Unable to reach OpenStreetMap Overpass servers at this moment."
        ) from last_error

    if client is not None:
        return await _query_mirrors(client)

    async with httpx.AsyncClient(
        timeout=OVERPASS_TIMEOUT_SECONDS,
        headers=OVERPASS_HEADERS,
    ) as managed_client:
        return await _query_mirrors(managed_client)
