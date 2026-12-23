from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.postgis_store import (  # noqa: E402
    close_postgis_pool,
    init_postgis_pool,
    is_postgis_enabled,
    upsert_worldpop_cells,
)
from app.services.pilot_cities import (  # noqa: E402
    BBox,
    PILOT_CITIES,
    is_point_in_bbox,
)

DEFAULT_WORLDPOP_SNAPSHOT_DIR = BACKEND_ROOT / "data" / "worldpop_snapshots"
DEFAULT_BATCH_SIZE = 1000
DEFAULT_DATASET_YEAR = 2020
DEFAULT_WORLDPOP_SOURCE = "worldpop-ind-1km"


def normalize_worldpop_record(
    raw: Dict[str, Any],
    *,
    city_slug: str,
    city_bbox: BBox,
) -> Optional[Dict[str, Any]]:
    """Validate and normalize a WorldPop grid cell record inside city_bbox."""
    lat = float(raw["lat"])
    lng = float(raw["lng"])
    pop = float(raw["population"])

    if not (math.isfinite(lat) and math.isfinite(lng) and math.isfinite(pop)):
        return None
    if pop <= 0.0 or not is_point_in_bbox(lat, lng, city_bbox):
        return None

    cell_id = str(raw.get("cell_id") or f"wp/{city_slug}/{lat:.4f}:{lng:.4f}").strip()
    return {
        "cell_id": cell_id,
        "city_slug": city_slug.strip().lower(),
        "lat": round(lat, 6),
        "lng": round(lng, 6),
        "population": round(pop, 2),
        "cell_area_sqkm": float(raw.get("cell_area_sqkm", 1.0)),
        "dataset_year": int(raw.get("dataset_year", DEFAULT_DATASET_YEAR)),
        "source": str(raw.get("source") or DEFAULT_WORLDPOP_SOURCE).strip(),
    }


def load_worldpop_snapshot(
    snapshot_path: Path,
    *,
    city_slug: str,
    city_bbox: Optional[BBox] = None,
) -> List[Dict[str, Any]]:
    """Load and validate a WorldPop JSON grid snapshot file."""
    slug = city_slug.strip().lower()
    bbox = city_bbox or PILOT_CITIES[slug]["bbox"]
    raw_items = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    if not isinstance(raw_items, list):
        raise ValueError(f"Expected JSON list in WorldPop snapshot: {snapshot_path}")

    records: List[Dict[str, Any]] = []
    seen_ids = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        rec = normalize_worldpop_record(item, city_slug=slug, city_bbox=bbox)
        if rec is None or rec["cell_id"] in seen_ids:
            continue
        seen_ids.add(rec["cell_id"])
        records.append(rec)

    return records


def ingest_batches(
    records: Iterable[Dict[str, Any]],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    upsert_fn: Callable[[List[Dict[str, Any]]], int] = upsert_worldpop_cells,
) -> int:
    """Batch-upsert WorldPop grid cell records."""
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


def ingest_worldpop_snapshot_file(
    city_slug: str,
    snapshot_path: Optional[Path] = None,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    upsert_fn: Callable[[List[Dict[str, Any]]], int] = upsert_worldpop_cells,
) -> int:
    """Load and upsert a curated pilot WorldPop snapshot into PostGIS worldpop_cells."""
    slug = city_slug.strip().lower()
    path = snapshot_path or (DEFAULT_WORLDPOP_SNAPSHOT_DIR / f"{slug}.json")
    records = load_worldpop_snapshot(
        path,
        city_slug=slug,
        city_bbox=PILOT_CITIES[slug]["bbox"],
    )
    return ingest_batches(records, batch_size=batch_size, upsert_fn=upsert_fn)


def ingest_geofabrik_worldpop_geotiff(
    geotiff_path: Path,
    *,
    city_slug: str,
    city_bbox: BBox,
    dataset_year: int = DEFAULT_DATASET_YEAR,
    batch_size: int = DEFAULT_BATCH_SIZE,
    upsert_fn: Callable[[List[Dict[str, Any]]], int] = upsert_worldpop_cells,
) -> int:
    """Clip a WorldPop India GeoTIFF raster to city_bbox using lazy-imported rasterio."""
    try:
        import rasterio  # type: ignore[import-not-found]
        from rasterio.windows import from_bounds  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "rasterio is required for --geotiff ingestion. Install it with "
            "'pip install rasterio' or use --seed-pilot-snapshots."
        ) from exc

    min_lat, min_lng, max_lat, max_lng = city_bbox
    records: List[Dict[str, Any]] = []

    with rasterio.open(str(geotiff_path)) as src:
        window = from_bounds(min_lng, min_lat, max_lng, max_lat, src.transform)
        data = src.read(1, window=window)
        win_transform = src.window_transform(window)
        nodata = src.nodata

        # Compute approximate cell area in sqkm from pixel resolution at city mid-latitude
        mid_lat = 0.5 * (min_lat + max_lat)
        deg_x = abs(float(src.res[0]))
        deg_y = abs(float(src.res[1]))
        km_x = deg_x * 111.32 * max(0.1, math.cos(math.radians(mid_lat)))
        km_y = deg_y * 110.574
        cell_area_sqkm = round(max(0.01, km_x * km_y), 4)

        rows_count, cols_count = data.shape
        for row_idx in range(rows_count):
            for col_idx in range(cols_count):
                val = float(data[row_idx, col_idx])
                if nodata is not None and math.isclose(val, float(nodata)):
                    continue
                if not math.isfinite(val) or val <= 0.0:
                    continue

                lng, lat = win_transform * (col_idx + 0.5, row_idx + 0.5)
                if not is_point_in_bbox(float(lat), float(lng), city_bbox):
                    continue

                records.append(
                    {
                        "cell_id": f"wp/{city_slug}/{row_idx}:{col_idx}",
                        "city_slug": city_slug,
                        "lat": round(float(lat), 6),
                        "lng": round(float(lng), 6),
                        "population": round(val, 2),
                        "cell_area_sqkm": cell_area_sqkm,
                        "dataset_year": dataset_year,
                        "source": DEFAULT_WORLDPOP_SOURCE,
                    }
                )

    return ingest_batches(records, batch_size=batch_size, upsert_fn=upsert_fn)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest WorldPop India GeoTIFF rasters or pilot snapshots into PostGIS."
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
    mode.add_argument("--geotiff", type=Path, help="Path to WorldPop India .tif raster")
    mode.add_argument("--snapshot", type=Path, help="Path to a WorldPop JSON snapshot file")
    mode.add_argument(
        "--seed-pilot-snapshots",
        action="store_true",
        help="Seed curated pilot WorldPop snapshots from backend/data/worldpop_snapshots/",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    load_dotenv(BACKEND_ROOT / ".env")
    args = parse_args(argv)

    target_slugs = list(PILOT_CITIES.keys()) if args.city == "all" else [args.city]
    if args.snapshot and len(target_slugs) > 1:
        raise ValueError("Specify --city lucknow or --city jaipur with --snapshot.")

    if not is_postgis_enabled():
        raise RuntimeError(
            "DATABASE_URL must be configured (postgresql://...) before WorldPop ingestion."
        )

    init_postgis_pool()
    try:
        total = 0
        for slug in target_slugs:
            bbox = PILOT_CITIES[slug]["bbox"]
            if args.geotiff:
                count = ingest_geofabrik_worldpop_geotiff(
                    args.geotiff,
                    city_slug=slug,
                    city_bbox=bbox,
                    batch_size=args.batch_size,
                )
            else:
                count = ingest_worldpop_snapshot_file(
                    slug,
                    snapshot_path=args.snapshot,
                    batch_size=args.batch_size,
                )
            print(f"[worldpop] {slug}: upserted {count} grid cells into PostGIS.")
            total += count
        print(f"[worldpop] Finished. Total cells upserted: {total}")
        return 0
    finally:
        close_postgis_pool()


if __name__ == "__main__":
    raise SystemExit(main())
