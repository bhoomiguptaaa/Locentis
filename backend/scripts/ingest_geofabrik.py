from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import httpx
from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.postgis_store import (  # noqa: E402
    close_postgis_pool,
    init_postgis_pool,
    is_postgis_enabled,
    upsert_osm_pois,
)
from app.services.overpass_service import (  # noqa: E402
    CATEGORY_TAG_SPECS,
    DEMAND_ANCHOR_RULES,
    resolve_poi_name,
)
from app.services.pilot_cities import (  # noqa: E402
    BBox,
    PILOT_CITIES,
    is_point_in_bbox,
)

DEFAULT_BATCH_SIZE = 1000
DEFAULT_GEOFABRIK_DIR = BACKEND_ROOT / "data" / "geofabrik"
DEFAULT_SNAPSHOT_DIR = BACKEND_ROOT / "data" / "pilot_snapshots"
DEFAULT_SNAPSHOT_SOURCE = "geofabrik-india"

PRIMARY_TAG_KEYS: Tuple[str, ...] = (
    "amenity",
    "shop",
    "office",
    "railway",
    "public_transport",
    "highway",
    "leisure",
    "landuse",
    "building",
)

POI_COLUMN_KEYS: Tuple[str, ...] = (
    "amenity",
    "shop",
    "office",
    "railway",
    "public_transport",
    "highway",
    "leisure",
    "landuse",
)


def _build_allowed_tag_values() -> Dict[str, Set[str]]:
    allowed: Dict[str, Set[str]] = {"highway": {"bus_stop"}}
    for key, values in DEMAND_ANCHOR_RULES:
        allowed.setdefault(key, set()).update(values)

    for category_spec in CATEGORY_TAG_SPECS.values():
        for bucket_rules in category_spec.values():
            for key, values in bucket_rules:
                allowed.setdefault(key, set()).update(values)

    return allowed


ALLOWED_TAG_VALUES: Dict[str, Set[str]] = _build_allowed_tag_values()


def resolve_relevant_osm_type(tags: Dict[str, Any]) -> Optional[str]:
    """Return primary 'key:value' OSM type if tags match Locentis commercial/anchor rules."""
    for key in PRIMARY_TAG_KEYS:
        valid_values = ALLOWED_TAG_VALUES.get(key)
        if not valid_values:
            continue
        raw_val = tags.get(key)
        if isinstance(raw_val, str):
            cleaned = raw_val.strip()
            if cleaned and ("*" in valid_values or cleaned in valid_values):
                return f"{key}:{cleaned}"
    return None


def extract_poi_record(
    osm_id: str,
    lat: float,
    lng: float,
    tags: Dict[str, Any],
    city_slug: str,
    city_bbox: BBox,
    explicit_name: Optional[str] = None,
    snapshot_source: str = DEFAULT_SNAPSHOT_SOURCE,
) -> Optional[Dict[str, Any]]:
    """Filter an OSM element to city bbox + commercial/anchor tags and normalize for PostGIS."""
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None
    if not is_point_in_bbox(lat, lng, city_bbox):
        return None

    clean_tags: Dict[str, str] = {
        str(k): v.strip()
        for k, v in tags.items()
        if isinstance(k, str) and isinstance(v, str) and v.strip()
    }
    osm_type = resolve_relevant_osm_type(clean_tags)
    if osm_type is None:
        return None

    name = (
        explicit_name.strip()
        if isinstance(explicit_name, str) and explicit_name.strip()
        else resolve_poi_name(clean_tags, osm_type)
    )

    record: Dict[str, Any] = {
        "osm_id": str(osm_id),
        "name": name,
        "osm_type": osm_type,
        "tags_json": clean_tags,
        "city_slug": city_slug.strip().lower(),
        "lat": round(float(lat), 6),
        "lng": round(float(lng), 6),
        "snapshot_source": snapshot_source,
    }
    for col in POI_COLUMN_KEYS:
        record[col] = clean_tags.get(col)

    return record


def load_snapshot_records(
    snapshot_path: Path,
    city_slug: str,
    city_bbox: BBox,
    snapshot_source: str = DEFAULT_SNAPSHOT_SOURCE,
) -> List[Dict[str, Any]]:
    """Load and validate a JSON POI snapshot file through extract_poi_record."""
    raw_data = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    if isinstance(raw_data, dict):
        items = raw_data.get("elements") or raw_data.get("pois") or []
    elif isinstance(raw_data, list):
        items = raw_data
    else:
        raise ValueError(f"Unsupported snapshot JSON format in {snapshot_path}")

    seen_ids: Set[str] = set()
    normalized: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        tags = item.get("tags") or item.get("tags_json") or {}
        if not isinstance(tags, dict):
            continue

        lat_val = item.get("lat")
        lng_val = item.get("lng") if item.get("lng") is not None else item.get("lon")
        if lat_val is None or lng_val is None:
            continue

        osm_id = str(item.get("osm_id") or item.get("id") or "").strip()
        if not osm_id or osm_id in seen_ids:
            continue

        rec = extract_poi_record(
            osm_id=osm_id,
            lat=float(lat_val),
            lng=float(lng_val),
            tags=tags,
            city_slug=city_slug,
            city_bbox=city_bbox,
            explicit_name=item.get("name"),
            snapshot_source=str(item.get("snapshot_source") or snapshot_source),
        )
        if rec is None:
            continue

        seen_ids.add(osm_id)
        normalized.append(rec)

    return normalized


def ingest_batches(
    records: Iterable[Dict[str, Any]],
    batch_size: int = DEFAULT_BATCH_SIZE,
    upsert_fn: Callable[[List[Dict[str, Any]]], int] = upsert_osm_pois,
) -> int:
    """Bulk-upsert POI records in fixed-size batches."""
    total = 0
    batch: List[Dict[str, Any]] = []
    for rec in records:
        batch.append(rec)
        if len(batch) >= batch_size:
            total += upsert_fn(batch)
            batch.clear()

    if batch:
        total += upsert_fn(batch)
    return total


def ingest_snapshot_file(
    snapshot_path: Path,
    city_slug: str,
    city_bbox: BBox,
    batch_size: int = DEFAULT_BATCH_SIZE,
    snapshot_source: str = DEFAULT_SNAPSHOT_SOURCE,
    upsert_fn: Callable[[List[Dict[str, Any]]], int] = upsert_osm_pois,
) -> int:
    """Load, validate, and bulk-upsert a curated pilot city JSON snapshot into PostGIS."""
    records = load_snapshot_records(
        snapshot_path=snapshot_path,
        city_slug=city_slug,
        city_bbox=city_bbox,
        snapshot_source=snapshot_source,
    )
    return ingest_batches(records, batch_size=batch_size, upsert_fn=upsert_fn)


def stream_pbf_file(
    pbf_path: Path,
    city_slug: str,
    city_bbox: BBox,
    batch_size: int = DEFAULT_BATCH_SIZE,
    snapshot_source: str = DEFAULT_SNAPSHOT_SOURCE,
    upsert_fn: Callable[[List[Dict[str, Any]]], int] = upsert_osm_pois,
) -> int:
    """Stream a Geofabrik .osm.pbf extract with pyosmium, clip to bbox, and batch-upsert."""
    try:
        import osmium  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "pyosmium ('osmium') is required for .osm.pbf streaming. "
            "Install it with 'pip install osmium' or use --snapshot / --seed-pilot-snapshots."
        ) from exc

    class _PilotPoiHandler(osmium.SimpleHandler):
        def __init__(self) -> None:
            super().__init__()
            self.buffer: List[Dict[str, Any]] = []
            self.seen_ids: Set[str] = set()
            self.upserted_count = 0

        def _maybe_flush(self) -> None:
            if len(self.buffer) >= batch_size:
                self.upserted_count += upsert_fn(self.buffer)
                self.buffer.clear()

        def _push_element(
            self,
            osm_id: str,
            lat: float,
            lng: float,
            raw_tags: Any,
        ) -> None:
            if osm_id in self.seen_ids:
                return
            tags = {str(t.k): str(t.v) for t in raw_tags}
            record = extract_poi_record(
                osm_id=osm_id,
                lat=lat,
                lng=lng,
                tags=tags,
                city_slug=city_slug,
                city_bbox=city_bbox,
                snapshot_source=snapshot_source,
            )
            if record is not None:
                self.seen_ids.add(osm_id)
                self.buffer.append(record)
                self._maybe_flush()

        def node(self, n: Any) -> None:
            if not n.location.valid():
                return
            self._push_element(f"node/{n.id}", n.location.lat, n.location.lon, n.tags)

        def way(self, w: Any) -> None:
            lat_sum = 0.0
            lng_sum = 0.0
            coord_count = 0
            for node_ref in w.nodes:
                if node_ref.location.valid():
                    lat_sum += float(node_ref.location.lat)
                    lng_sum += float(node_ref.location.lon)
                    coord_count += 1
            if coord_count == 0:
                return
            self._push_element(
                f"way/{w.id}",
                lat_sum / coord_count,
                lng_sum / coord_count,
                w.tags,
            )

        def flush_remaining(self) -> None:
            if self.buffer:
                self.upserted_count += upsert_fn(self.buffer)
                self.buffer.clear()

    handler = _PilotPoiHandler()
    handler.apply_file(str(pbf_path), locations=True)
    handler.flush_remaining()
    return handler.upserted_count


def download_geofabrik_extract(url: str, dest_dir: Path = DEFAULT_GEOFABRIK_DIR) -> Path:
    """Download a Geofabrik .osm.pbf extract into dest_dir unless already cached non-empty."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = url.rstrip("/").split("/")[-1]
    dest_path = dest_dir / filename
    if dest_path.exists() and dest_path.stat().st_size > 0:
        print(f"[geofabrik] Using cached extract: {dest_path}")
        return dest_path

    temp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    print(f"[geofabrik] Downloading {url} -> {dest_path}")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as response:
        response.raise_for_status()
        total_bytes = int(response.headers.get("content-length") or 0)
        downloaded = 0
        next_report_mb = 25
        with temp_path.open("wb") as fh:
            for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                fh.write(chunk)
                downloaded += len(chunk)
                downloaded_mb = downloaded / (1024 * 1024)
                if downloaded_mb >= next_report_mb:
                    if total_bytes > 0:
                        pct = (downloaded / total_bytes) * 100.0
                        print(f"[geofabrik] Downloaded {downloaded_mb:.1f} MB ({pct:.1f}%)")
                    else:
                        print(f"[geofabrik] Downloaded {downloaded_mb:.1f} MB")
                    next_report_mb += 25

    temp_path.replace(dest_path)
    print(f"[geofabrik] Download complete: {dest_path}")
    return dest_path


def _resolve_target_cities(city_arg: str) -> List[Dict[str, Any]]:
    key = city_arg.strip().lower()
    if key == "all":
        return list(PILOT_CITIES.values())
    if key not in PILOT_CITIES:
        valid = ", ".join(list(PILOT_CITIES.keys()) + ["all"])
        raise ValueError(f"Unknown pilot city '{city_arg}'. Choose one of: {valid}")
    return [PILOT_CITIES[key]]


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest Geofabrik India .osm.pbf extracts or pilot JSON snapshots into PostGIS."
    )
    parser.add_argument(
        "--city",
        default="all",
        choices=["lucknow", "jaipur", "all"],
        help="Target pilot city slug or 'all' (default: all)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help="Upsert batch size (default: 1000)",
    )

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pbf", type=Path, help="Path to local .osm.pbf extract")
    mode.add_argument(
        "--download",
        action="store_true",
        help="Download Geofabrik extract for selected city into backend/data/geofabrik/",
    )
    mode.add_argument("--snapshot", type=Path, help="Path to a specific snapshot JSON file")
    mode.add_argument(
        "--seed-pilot-snapshots",
        action="store_true",
        help="Seed curated pilot JSON snapshots from backend/data/pilot_snapshots/",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    load_dotenv(BACKEND_ROOT / ".env")
    args = parse_args(argv)
    cities = _resolve_target_cities(args.city)

    if args.snapshot and len(cities) > 1:
        raise ValueError("Specify --city lucknow or --city jaipur when passing a single --snapshot file.")

    if not is_postgis_enabled():
        raise RuntimeError(
            "DATABASE_URL must be configured (postgresql://...) before running ingestion."
        )

    init_postgis_pool()
    try:
        total_upserted = 0
        for city in cities:
            slug = city["slug"]
            bbox = city["bbox"]

            if args.pbf:
                count = stream_pbf_file(
                    pbf_path=args.pbf,
                    city_slug=slug,
                    city_bbox=bbox,
                    batch_size=args.batch_size,
                )
            elif args.download:
                extract_path = download_geofabrik_extract(city["geofabrik_url"])
                count = stream_pbf_file(
                    pbf_path=extract_path,
                    city_slug=slug,
                    city_bbox=bbox,
                    batch_size=args.batch_size,
                )
            else:
                snap_path = args.snapshot or (DEFAULT_SNAPSHOT_DIR / f"{slug}.json")
                count = ingest_snapshot_file(
                    snapshot_path=snap_path,
                    city_slug=slug,
                    city_bbox=bbox,
                    batch_size=args.batch_size,
                )

            print(f"[ingest] {city['name']} ({slug}): upserted {count} POIs into PostGIS.")
            total_upserted += count

        print(f"[ingest] Finished. Total POIs upserted: {total_upserted}")
        return 0
    finally:
        close_postgis_pool()


if __name__ == "__main__":
    raise SystemExit(main())
