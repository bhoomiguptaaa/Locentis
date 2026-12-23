from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError

from app.db.postgis_store import (
    is_postgis_enabled,
    query_postgis_pois,
    query_postgis_pois_in_polygon,
)
from app.models.validation_schemas import (
    DatasetSummary,
    SelfExclusionResult,
    ValidationOutlet,
)
from app.services.isochrone_service import (
    build_fallback_isochrone,
    point_in_geojson_polygon,
)
from app.services.overpass_service import (
    classify_osm_tags,
    haversine_distance_m,
    resolve_poi_name,
)

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VALIDATION_DIR = BACKEND_ROOT / "data" / "validation"
DEFAULT_OUTLETS_CSV = DEFAULT_VALIDATION_DIR / "pilot_outlets.csv"
DEFAULT_PILOT_SNAPSHOT_DIR = BACKEND_ROOT / "data" / "pilot_snapshots"

POI_BUCKETS: Tuple[str, ...] = ("competitors", "demand_anchors", "complementary")

GENERIC_NAME_TOKENS = frozenset(
    {
        "cafe",
        "coffee",
        "restaurant",
        "kitchen",
        "store",
        "mart",
        "clinic",
        "lucknow",
        "jaipur",
        "roasters",
        "roastery",
        "the",
        "and",
        "house",
        "studio",
        "pvt",
        "ltd",
    }
)

_INT_FIELDS = ("opened_year", "closed_year", "months_open")


def _empty_buckets() -> Dict[str, List[Dict[str, Any]]]:
    return {bucket: [] for bucket in POI_BUCKETS}


def _parse_int(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    return int(float(text))


def _parse_outlet_row(row: Dict[str, Any]) -> Dict[str, Any]:
    payload: Dict[str, Any] = {}
    for key, value in row.items():
        if key is None:
            continue
        cleaned_key = key.strip()
        if isinstance(value, str):
            value = value.strip()
        payload[cleaned_key] = value

    for field in _INT_FIELDS:
        if field in payload:
            payload[field] = _parse_int(payload[field])

    for field in ("osm_id", "notes", "verification_source", "audit_tier"):
        if field in payload and payload[field] == "":
            if field in ("osm_id", "notes"):
                payload[field] = None if field == "osm_id" else ""
            else:
                payload.pop(field, None)
    return payload


def _compute_summary(outlets: List[ValidationOutlet]) -> DatasetSummary:
    total = len(outlets)
    operating = sum(1 for o in outlets if o.status == "operating")
    closed = sum(1 for o in outlets if o.status == "closed")
    closure_rate = round((closed / total) * 100.0, 1) if total else 0.0

    by_city: Dict[str, Dict[str, int]] = {}
    by_category: Dict[str, Dict[str, int]] = {}
    by_audit_tier: Dict[str, int] = {}

    for outlet in outlets:
        city_stats = by_city.setdefault(
            outlet.city_slug, {"total": 0, "operating": 0, "closed": 0}
        )
        city_stats["total"] += 1
        city_stats[outlet.status] += 1

        category = str(outlet.business_category)
        cat_stats = by_category.setdefault(
            category, {"total": 0, "operating": 0, "closed": 0}
        )
        cat_stats["total"] += 1
        cat_stats[outlet.status] += 1

        by_audit_tier[outlet.audit_tier] = by_audit_tier.get(outlet.audit_tier, 0) + 1

    warnings: List[str] = []
    if total < 50:
        warnings.append(
            f"Validation dataset has fewer than 50 outlets ({total}); "
            "closure rates may be statistically unstable."
        )
    if closed == 0:
        warnings.append(
            "Validation dataset contains 0 closed outlets; survivorship bias is likely."
        )
    if total > 0 and closure_rate < 20.0:
        warnings.append(
            f"Closed-outlet share is below 20% ({closure_rate}%); "
            "survivorship bias may inflate backtest accuracy."
        )
    if total > 0 and closure_rate > 80.0:
        warnings.append(
            f"Closed-outlet share is above 80% ({closure_rate}%); "
            "dataset may not reflect the live operating market."
        )

    return DatasetSummary(
        total_outlets=total,
        operating_count=operating,
        closed_count=closed,
        closure_rate_pct=closure_rate,
        by_city=by_city,
        by_category=by_category,
        by_audit_tier=by_audit_tier,
        survivorship_warnings=warnings,
    )


REQUIRED_COLUMNS: Tuple[str, ...] = (
    "outlet_id",
    "name",
    "city_slug",
    "lat",
    "lng",
    "business_category",
    "service_mode",
    "status",
    "verification_source",
)


def _format_validation_error(row_number: int, error: ValidationError) -> str:
    parts: List[str] = []
    for item in error.errors():
        loc = ".".join(str(part) for part in item.get("loc", ()))
        msg = str(item.get("msg", "Invalid value")).replace("Value error, ", "")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return f"Invalid validation row {row_number}: " + "; ".join(parts)


def load_validation_dataset_from_text(
    csv_content: str,
) -> Tuple[List[ValidationOutlet], DatasetSummary]:
    """Parse a validation CSV from raw text, validate every row, and reject duplicate IDs."""
    raw_lines = str(csv_content or "").splitlines()
    data_lines = [
        line for line in raw_lines if line.strip() and not line.lstrip().startswith("#")
    ]
    if not data_lines:
        raise ValueError("Validation CSV is empty; a header row and at least one outlet row are required.")

    reader = csv.DictReader(data_lines)
    if reader.fieldnames is None:
        raise ValueError("Validation CSV has no header row.")
    headers = [(name or "").strip() for name in reader.fieldnames]
    reader.fieldnames = headers
    missing = [col for col in REQUIRED_COLUMNS if col not in headers]
    if missing:
        raise ValueError(
            "Validation CSV is missing required column(s): " + ", ".join(missing) + "."
        )

    outlets: List[ValidationOutlet] = []
    seen_ids: set[str] = set()
    for row_number, row in enumerate(reader, start=2):
        try:
            payload = _parse_outlet_row(row)
            outlet = ValidationOutlet.model_validate(payload)
        except ValidationError as exc:
            raise ValueError(_format_validation_error(row_number, exc)) from exc
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid validation row {row_number}: {exc}") from exc
        if outlet.outlet_id in seen_ids:
            raise ValueError(
                f"Duplicate outlet_id in validation dataset: {outlet.outlet_id}"
            )
        seen_ids.add(outlet.outlet_id)
        outlets.append(outlet)

    return outlets, _compute_summary(outlets)


def load_validation_dataset(
    csv_path: Optional[Path] = None,
) -> Tuple[List[ValidationOutlet], DatasetSummary]:
    """Parse a validation CSV, validate every row, reject duplicate IDs, and summarize."""
    path = Path(csv_path) if csv_path is not None else DEFAULT_OUTLETS_CSV
    if not path.exists():
        raise FileNotFoundError(f"Validation dataset CSV not found: {path}")

    return load_validation_dataset_from_text(path.read_text(encoding="utf-8"))


def normalize_outlet_name(name: str) -> str:
    """Normalize an outlet name by lowercasing and stripping punctuation and generic tokens."""
    lowered = str(name or "").lower()
    cleaned = re.sub(r"[^a-z0-9]+", " ", lowered)
    tokens = [token for token in cleaned.split() if token and token not in GENERIC_NAME_TOKENS]
    return " ".join(tokens)


def _names_match(left: str, right: str) -> bool:
    norm_left = normalize_outlet_name(left)
    norm_right = normalize_outlet_name(right)
    if not norm_left or not norm_right:
        return False
    if norm_left == norm_right:
        return True
    left_tokens = set(norm_left.split())
    right_tokens = set(norm_right.split())
    union = left_tokens | right_tokens
    if not union:
        return False
    return (len(left_tokens & right_tokens) / len(union)) >= 0.7


def _match_reason(
    outlet: ValidationOutlet,
    bucket: str,
    poi: Dict[str, Any],
    name_match_radius_m: float,
    colocated_radius_m: float,
) -> Optional[str]:
    poi_id = str(poi.get("id", ""))
    if outlet.osm_id and poi_id == outlet.osm_id:
        return "exact_osm_id"

    try:
        poi_lat = float(poi["lat"])
        poi_lng = float(poi["lng"])
    except (KeyError, TypeError, ValueError):
        return None

    distance_m = haversine_distance_m(outlet.lat, outlet.lng, poi_lat, poi_lng)
    if distance_m <= name_match_radius_m and _names_match(
        outlet.name, str(poi.get("name", ""))
    ):
        return "name_and_proximity"
    if bucket == "competitors" and distance_m <= colocated_radius_m:
        return "co_located_same_category"
    return None


def exclude_self_from_pois(
    outlet: ValidationOutlet,
    pois_by_bucket: Dict[str, List[Dict[str, Any]]],
    name_match_radius_m: float = 75.0,
    colocated_radius_m: float = 20.0,
) -> SelfExclusionResult:
    """Scrub a validation outlet's own POI from buckets without mutating the input."""
    filtered: Dict[str, List[Dict[str, Any]]] = {}
    for bucket in POI_BUCKETS:
        filtered[bucket] = [dict(poi) for poi in pois_by_bucket.get(bucket, [])]
    for key, value in pois_by_bucket.items():
        if key not in filtered:
            filtered[key] = list(value)

    excluded_ids: List[str] = []
    reasons: List[str] = []
    reason_counts: Dict[str, int] = {}

    for bucket in POI_BUCKETS:
        kept: List[Dict[str, Any]] = []
        for poi in filtered[bucket]:
            reason = _match_reason(
                outlet,
                bucket,
                poi,
                name_match_radius_m=name_match_radius_m,
                colocated_radius_m=colocated_radius_m,
            )
            if reason is None:
                kept.append(poi)
                continue
            excluded_ids.append(str(poi.get("id", "")))
            if reason not in reasons:
                reasons.append(reason)
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        filtered[bucket] = kept

    return SelfExclusionResult(
        filtered_pois=filtered,
        excluded_count=len(excluded_ids),
        excluded_poi_ids=excluded_ids,
        exclusion_reasons=reasons,
        exclusion_reason_counts=reason_counts,
    )


def _load_snapshot_records(city_slug: str) -> List[Dict[str, Any]]:
    snapshot_path = DEFAULT_PILOT_SNAPSHOT_DIR / f"{city_slug}.json"
    if not snapshot_path.exists():
        return []
    raw = json.loads(snapshot_path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict) and isinstance(raw.get("records"), list):
        return [item for item in raw["records"] if isinstance(item, dict)]
    return []


def _buckets_from_snapshot(
    outlet: ValidationOutlet,
    radius_m: int,
    travel_time_min: int,
) -> Dict[str, List[Dict[str, Any]]]:
    buckets = _empty_buckets()
    polygon = (
        build_fallback_isochrone(
            lat=outlet.lat,
            lng=outlet.lng,
            travel_time_min=travel_time_min,
        )
        if outlet.service_mode == "delivery"
        else None
    )

    for record in _load_snapshot_records(outlet.city_slug):
        tags = record.get("tags")
        if not isinstance(tags, dict):
            continue
        classification = classify_osm_tags(tags, outlet.business_category)
        if classification is None:
            continue
        try:
            lat = float(record["lat"])
            lng = float(record["lng"])
        except (KeyError, TypeError, ValueError):
            continue

        if polygon is not None:
            if not point_in_geojson_polygon(lng, lat, polygon):
                continue
        elif haversine_distance_m(outlet.lat, outlet.lng, lat, lng) > float(radius_m):
            continue

        bucket, osm_type = classification
        poi_id = str(record.get("osm_id") or f"snapshot/{outlet.city_slug}/{lat},{lng}")
        raw_name = record.get("name")
        name = (
            raw_name.strip()
            if isinstance(raw_name, str) and raw_name.strip()
            else resolve_poi_name(tags, osm_type)
        )
        buckets[bucket].append(
            {
                "id": poi_id,
                "name": name,
                "bucket": bucket,
                "osm_type": osm_type,
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "distance_m": haversine_distance_m(outlet.lat, outlet.lng, lat, lng),
            }
        )

    for items in buckets.values():
        items.sort(key=lambda poi: (poi["distance_m"], poi["id"]))
    return buckets


def _buckets_from_postgis(
    outlet: ValidationOutlet,
    radius_m: int,
    travel_time_min: int,
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    try:
        if outlet.service_mode == "delivery":
            polygon = build_fallback_isochrone(
                lat=outlet.lat,
                lng=outlet.lng,
                travel_time_min=travel_time_min,
            )
            return query_postgis_pois_in_polygon(
                lat=outlet.lat,
                lng=outlet.lng,
                polygon_geojson=polygon,
                business_category=outlet.business_category,
            )
        return query_postgis_pois(
            lat=outlet.lat,
            lng=outlet.lng,
            radius_m=radius_m,
            business_category=outlet.business_category,
        )
    except Exception:
        return None


def load_pilot_osm_pois_for_outlet(
    outlet: ValidationOutlet,
    radius_m: int = 1000,
    travel_time_min: int = 15,
) -> Tuple[Dict[str, List[Dict[str, Any]]], SelfExclusionResult]:
    """Fetch candidate POIs for an outlet and apply strict leave-one-out self-exclusion."""
    raw_buckets: Optional[Dict[str, List[Dict[str, Any]]]] = None
    if is_postgis_enabled():
        raw_buckets = _buckets_from_postgis(
            outlet,
            radius_m=radius_m,
            travel_time_min=travel_time_min,
        )

    if raw_buckets is None:
        raw_buckets = _buckets_from_snapshot(
            outlet,
            radius_m=radius_m,
            travel_time_min=travel_time_min,
        )

    exclusion = exclude_self_from_pois(outlet, raw_buckets)
    return exclusion.filtered_pois, exclusion
