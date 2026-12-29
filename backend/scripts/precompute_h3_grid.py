from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.h3_store import get_h3_coverage_stats, query_hex_scores  # noqa: E402
from app.services.h3_grid_service import (  # noqa: E402
    ALL_BUSINESS_CATEGORIES,
    DEFAULT_H3_RESOLUTION,
    precompute_city_grid,
)
from app.services.pilot_cities import PILOT_CITIES  # noqa: E402


def _print_top_hexes(city_slug: str, category: str, limit: int = 3) -> None:
    rows = query_hex_scores(city_slug=city_slug, business_category=category)
    print(f"  Top {min(limit, len(rows))} for {category} ({len(rows)} hexes):")
    for rank, row in enumerate(rows[:limit], start=1):
        print(
            f"    {rank}. {row.hex_id} | {row.locality_label:<32} | "
            f"LVI {row.viability_score:>5.1f} ({row.grade:<2}) | "
            f"Rent ₹{int(round(row.estimated_rent_mid))}/sq.ft "
            f"(₹{int(round(row.estimated_monthly_rent_inr)):,}/mo) | "
            f"{row.population_density_per_sqkm:,}/km²"
        )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Precompute H3 hexagonal spatial viability grids for Locentis pilot cities."
    )
    parser.add_argument(
        "--city",
        choices=[*sorted(PILOT_CITIES.keys()), "all"],
        default="all",
        help="Target pilot city slug or 'all' (default: all).",
    )
    parser.add_argument(
        "--category",
        choices=[*ALL_BUSINESS_CATEGORIES, "all"],
        default="all",
        help="Target business category or 'all' (default: all).",
    )
    parser.add_argument(
        "--resolution",
        type=int,
        default=DEFAULT_H3_RESOLUTION,
        help=f"H3 grid resolution (default: {DEFAULT_H3_RESOLUTION}).",
    )
    args = parser.parse_args(argv)

    target_cities = (
        ["lucknow", "jaipur"] if args.city == "all" else [args.city]
    )
    target_categories = (
        list(ALL_BUSINESS_CATEGORIES)
        if args.category == "all"
        else [args.category]
    )

    print(
        f"\nLocentis H3 Hexagonal Grid Precomputation (res={args.resolution})"
    )
    print("=" * 78)

    for slug in target_cities:
        summary = precompute_city_grid(
            city_slug=slug,
            categories=target_categories,
            resolution=args.resolution,
        )
        print(
            f"\nCity: {summary.city_slug.upper()} | "
            f"Hexes: {summary.hex_count} | "
            f"Categories: {len(summary.categories_computed)} | "
            f"Stored rows: {summary.total_records_stored} | "
            f"Elapsed: {summary.duration_ms:.1f} ms"
        )
        for preview_cat in ("cafe_fnb", "cloud_kitchen"):
            if preview_cat in summary.categories_computed:
                _print_top_hexes(slug, preview_cat, limit=3)

    stats = get_h3_coverage_stats()
    print("\nStore Coverage Summary:")
    for slug, info in stats.items():
        print(
            f"  - {slug}: {info['hex_count']} unique H3 hexes, "
            f"{info['total_rows']} precomputed category-hex rows"
        )
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
