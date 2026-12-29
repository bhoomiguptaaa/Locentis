from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from app.db.postgis_store import (
    init_postgis_pool,
    is_postgis_enabled,
    pg_get_h3_coverage_stats,
    pg_get_hex_score_by_id,
    pg_query_hex_scores,
    pg_upsert_hex_scores,
)
from app.db.spatial_cache import get_db_path
from app.models.discovery_schemas import HexScoreRecord

_HEX_SELECT_COLUMNS = """
    hex_id, city_slug, business_category, service_mode, resolution,
    center_lat, center_lng, boundary_geojson, locality_label,
    viability_score, grade, confidence, sub_scores_json,
    estimated_rent_low, estimated_rent_mid, estimated_rent_high,
    default_area_sqft, estimated_monthly_rent_inr, estimated_setup_capex_inr,
    competitor_count, anchor_count, complementary_count,
    population_density_per_sqkm, estimated_population,
    cluster_state, agglomeration_bonus, reasons_json, risks_json,
    computed_at
"""


def init_h3_table(db_path: Optional[Path] = None) -> None:
    """Create the h3_hex_scores table in PostGIS (when active) or SQLite."""
    if db_path is None and is_postgis_enabled():
        init_postgis_pool()
        return

    target_path = db_path or get_db_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(target_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS h3_hex_scores (
                hex_id TEXT NOT NULL,
                city_slug TEXT NOT NULL,
                business_category TEXT NOT NULL,
                service_mode TEXT NOT NULL,
                resolution INTEGER NOT NULL DEFAULT 8,
                center_lat REAL NOT NULL,
                center_lng REAL NOT NULL,
                boundary_geojson TEXT NOT NULL,
                locality_label TEXT NOT NULL,
                viability_score REAL NOT NULL,
                grade TEXT NOT NULL,
                confidence TEXT NOT NULL,
                sub_scores_json TEXT NOT NULL,
                estimated_rent_low REAL NOT NULL,
                estimated_rent_mid REAL NOT NULL,
                estimated_rent_high REAL NOT NULL,
                default_area_sqft INTEGER NOT NULL,
                estimated_monthly_rent_inr REAL NOT NULL,
                estimated_setup_capex_inr REAL NOT NULL,
                competitor_count INTEGER NOT NULL,
                anchor_count INTEGER NOT NULL,
                complementary_count INTEGER NOT NULL,
                population_density_per_sqkm INTEGER NOT NULL,
                estimated_population INTEGER NOT NULL,
                cluster_state TEXT NOT NULL,
                agglomeration_bonus REAL NOT NULL,
                reasons_json TEXT NOT NULL,
                risks_json TEXT NOT NULL,
                computed_at TEXT NOT NULL,
                PRIMARY KEY (hex_id, business_category, service_mode)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_h3_hex_scores_city_cat
            ON h3_hex_scores (city_slug, business_category, service_mode, viability_score DESC, hex_id ASC)
            """
        )
        conn.commit()


def _sqlite_row_to_hex_record(row: sqlite3.Row) -> HexScoreRecord:
    return HexScoreRecord(
        hex_id=str(row["hex_id"]),
        city_slug=str(row["city_slug"]),
        business_category=row["business_category"],
        service_mode=row["service_mode"],
        resolution=int(row["resolution"]),
        center_lat=float(row["center_lat"]),
        center_lng=float(row["center_lng"]),
        boundary_geojson=json.loads(row["boundary_geojson"]),
        locality_label=str(row["locality_label"]),
        viability_score=float(row["viability_score"]),
        grade=str(row["grade"]),
        confidence=str(row["confidence"]),
        sub_scores=json.loads(row["sub_scores_json"]),
        estimated_rent_low=float(row["estimated_rent_low"]),
        estimated_rent_mid=float(row["estimated_rent_mid"]),
        estimated_rent_high=float(row["estimated_rent_high"]),
        default_area_sqft=int(row["default_area_sqft"]),
        estimated_monthly_rent_inr=float(row["estimated_monthly_rent_inr"]),
        estimated_setup_capex_inr=float(row["estimated_setup_capex_inr"]),
        competitor_count=int(row["competitor_count"]),
        anchor_count=int(row["anchor_count"]),
        complementary_count=int(row["complementary_count"]),
        population_density_per_sqkm=int(row["population_density_per_sqkm"]),
        estimated_population=int(row["estimated_population"]),
        cluster_state=str(row["cluster_state"]),
        agglomeration_bonus=float(row["agglomeration_bonus"]),
        reasons=list(json.loads(row["reasons_json"])),
        risks=list(json.loads(row["risks_json"])),
        computed_at=str(row["computed_at"]),
    )


def upsert_hex_scores(
    records: Sequence[HexScoreRecord],
    db_path: Optional[Path] = None,
) -> int:
    """Batch upsert H3 hex score records into PostGIS (when active) or SQLite."""
    if not records:
        return 0

    if db_path is None and is_postgis_enabled():
        return pg_upsert_hex_scores(records)

    target_path = db_path or get_db_path()
    init_h3_table(target_path)

    rows: List[Tuple[object, ...]] = [
        (
            rec.hex_id,
            rec.city_slug.strip().lower(),
            rec.business_category,
            rec.service_mode,
            int(rec.resolution),
            float(rec.center_lat),
            float(rec.center_lng),
            json.dumps(rec.boundary_geojson),
            rec.locality_label,
            float(rec.viability_score),
            rec.grade,
            rec.confidence,
            json.dumps(rec.sub_scores),
            float(rec.estimated_rent_low),
            float(rec.estimated_rent_mid),
            float(rec.estimated_rent_high),
            int(rec.default_area_sqft),
            float(rec.estimated_monthly_rent_inr),
            float(rec.estimated_setup_capex_inr),
            int(rec.competitor_count),
            int(rec.anchor_count),
            int(rec.complementary_count),
            int(rec.population_density_per_sqkm),
            int(rec.estimated_population),
            rec.cluster_state,
            float(rec.agglomeration_bonus),
            json.dumps(rec.reasons),
            json.dumps(rec.risks),
            rec.computed_at,
        )
        for rec in records
    ]

    sql = """
        INSERT INTO h3_hex_scores (
            hex_id, city_slug, business_category, service_mode, resolution,
            center_lat, center_lng, boundary_geojson, locality_label,
            viability_score, grade, confidence, sub_scores_json,
            estimated_rent_low, estimated_rent_mid, estimated_rent_high,
            default_area_sqft, estimated_monthly_rent_inr, estimated_setup_capex_inr,
            competitor_count, anchor_count, complementary_count,
            population_density_per_sqkm, estimated_population,
            cluster_state, agglomeration_bonus, reasons_json, risks_json,
            computed_at
        )
        VALUES (
            ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?,
            ?, ?, ?,
            ?, ?, ?,
            ?, ?,
            ?, ?, ?, ?,
            ?
        )
        ON CONFLICT (hex_id, business_category, service_mode) DO UPDATE SET
            city_slug = excluded.city_slug,
            resolution = excluded.resolution,
            center_lat = excluded.center_lat,
            center_lng = excluded.center_lng,
            boundary_geojson = excluded.boundary_geojson,
            locality_label = excluded.locality_label,
            viability_score = excluded.viability_score,
            grade = excluded.grade,
            confidence = excluded.confidence,
            sub_scores_json = excluded.sub_scores_json,
            estimated_rent_low = excluded.estimated_rent_low,
            estimated_rent_mid = excluded.estimated_rent_mid,
            estimated_rent_high = excluded.estimated_rent_high,
            default_area_sqft = excluded.default_area_sqft,
            estimated_monthly_rent_inr = excluded.estimated_monthly_rent_inr,
            estimated_setup_capex_inr = excluded.estimated_setup_capex_inr,
            competitor_count = excluded.competitor_count,
            anchor_count = excluded.anchor_count,
            complementary_count = excluded.complementary_count,
            population_density_per_sqkm = excluded.population_density_per_sqkm,
            estimated_population = excluded.estimated_population,
            cluster_state = excluded.cluster_state,
            agglomeration_bonus = excluded.agglomeration_bonus,
            reasons_json = excluded.reasons_json,
            risks_json = excluded.risks_json,
            computed_at = excluded.computed_at
    """

    with sqlite3.connect(str(target_path)) as conn:
        conn.executemany(sql, rows)
        conn.commit()

    return len(rows)


def query_hex_scores(
    city_slug: str,
    business_category: str,
    service_mode: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[HexScoreRecord]:
    """Query precomputed H3 hex scores ordered deterministically by score descending."""
    if db_path is None and is_postgis_enabled():
        return pg_query_hex_scores(
            city_slug=city_slug,
            business_category=business_category,
            service_mode=service_mode,
        )

    target_path = db_path or get_db_path()
    init_h3_table(target_path)
    slug = city_slug.strip().lower()

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        if service_mode is not None:
            cursor = conn.execute(
                f"""
                SELECT {_HEX_SELECT_COLUMNS}
                FROM h3_hex_scores
                WHERE city_slug = ?
                  AND business_category = ?
                  AND service_mode = ?
                ORDER BY viability_score DESC, hex_id ASC
                """,
                (slug, business_category, service_mode),
            )
        else:
            cursor = conn.execute(
                f"""
                SELECT {_HEX_SELECT_COLUMNS}
                FROM h3_hex_scores
                WHERE city_slug = ?
                  AND business_category = ?
                ORDER BY viability_score DESC, hex_id ASC
                """,
                (slug, business_category),
            )
        rows = cursor.fetchall()

    return [_sqlite_row_to_hex_record(row) for row in rows]


def get_hex_score_by_id(
    hex_id: str,
    business_category: str,
    service_mode: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Optional[HexScoreRecord]:
    """Retrieve a single precomputed hex score record by hex_id and category."""
    if db_path is None and is_postgis_enabled():
        return pg_get_hex_score_by_id(
            hex_id=hex_id,
            business_category=business_category,
            service_mode=service_mode,
        )

    target_path = db_path or get_db_path()
    init_h3_table(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        if service_mode is not None:
            cursor = conn.execute(
                f"""
                SELECT {_HEX_SELECT_COLUMNS}
                FROM h3_hex_scores
                WHERE hex_id = ?
                  AND business_category = ?
                  AND service_mode = ?
                LIMIT 1
                """,
                (hex_id, business_category, service_mode),
            )
        else:
            cursor = conn.execute(
                f"""
                SELECT {_HEX_SELECT_COLUMNS}
                FROM h3_hex_scores
                WHERE hex_id = ?
                  AND business_category = ?
                ORDER BY viability_score DESC, service_mode ASC
                LIMIT 1
                """,
                (hex_id, business_category),
            )
        row = cursor.fetchone()

    return _sqlite_row_to_hex_record(row) if row is not None else None


def get_h3_coverage_stats(
    db_path: Optional[Path] = None,
) -> Dict[str, Dict[str, int]]:
    """Return {city_slug: {hex_count, total_rows}} coverage telemetry."""
    if db_path is None and is_postgis_enabled():
        return pg_get_h3_coverage_stats()

    target_path = db_path or get_db_path()
    init_h3_table(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                city_slug,
                COUNT(DISTINCT hex_id) AS hex_count,
                COUNT(*) AS total_rows
            FROM h3_hex_scores
            GROUP BY city_slug
            ORDER BY city_slug ASC
            """
        ).fetchall()

    return {
        str(row["city_slug"]): {
            "hex_count": int(row["hex_count"]),
            "total_rows": int(row["total_rows"]),
        }
        for row in rows
    }
