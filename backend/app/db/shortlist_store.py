from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from app.db.postgis_store import (
    init_postgis_pool,
    is_postgis_enabled,
    pg_delete_saved_site,
    pg_get_saved_sites_by_ids,
    pg_list_saved_sites,
    pg_save_site,
)
from app.db.spatial_cache import get_db_path
from app.models.schemas import (
    SavedSiteDetail,
    SavedSiteSummary,
    SiteAnalyzeResponse,
    UnitEconomicsResponse,
)


def init_shortlist_table(db_path: Optional[Path] = None) -> None:
    """Create the saved_sites shortlist table in PostGIS (when enabled) or SQLite."""
    if db_path is None and is_postgis_enabled():
        init_postgis_pool()
        return

    target_path = db_path or get_db_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(target_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS saved_sites (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                city_name TEXT NOT NULL,
                lat REAL NOT NULL,
                lng REAL NOT NULL,
                radius_m INTEGER NOT NULL,
                business_category TEXT NOT NULL,
                viability_score REAL NOT NULL,
                grade TEXT NOT NULL,
                estimated_rent_mid REAL NOT NULL,
                break_even_orders_day REAL NOT NULL,
                payback_months REAL,
                analysis_json TEXT NOT NULL,
                economics_json TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_saved_sites_created
            ON saved_sites (created_at DESC)
            """
        )
        conn.commit()


def save_site(
    label: str,
    site_analysis: SiteAnalyzeResponse,
    unit_economics: UnitEconomicsResponse,
    notes: str = "",
    db_path: Optional[Path] = None,
) -> SavedSiteDetail:
    """Persist a scanned site and its unit economics to PostGIS or SQLite."""
    if db_path is None and is_postgis_enabled():
        return pg_save_site(
            label=label,
            site_analysis=site_analysis,
            unit_economics=unit_economics,
            notes=notes,
        )

    target_path = db_path or get_db_path()
    init_shortlist_table(target_path)

    site_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    city_name = (site_analysis.location.city_name or "Indian Market Site").strip()
    rent_estimate = site_analysis.scoring.estimated_rent_inr_sqft
    estimated_rent_mid = float(
        rent_estimate.effective_rent_inr_sqft
        if rent_estimate.effective_rent_inr_sqft is not None
        else rent_estimate.mid
    )
    break_even_orders_day = float(unit_economics.break_even_orders_per_day)
    payback_months = unit_economics.scenarios["base"].payback_months

    analysis_json = site_analysis.model_dump_json()
    economics_json = unit_economics.model_dump_json()

    with sqlite3.connect(str(target_path)) as conn:
        conn.execute(
            """
            INSERT INTO saved_sites (
                id, label, city_name, lat, lng, radius_m, business_category,
                viability_score, grade, estimated_rent_mid, break_even_orders_day,
                payback_months, analysis_json, economics_json, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                site_id,
                label.strip(),
                city_name,
                float(site_analysis.location.lat),
                float(site_analysis.location.lng),
                int(site_analysis.radius_m),
                str(site_analysis.business_category),
                float(site_analysis.scoring.viability_score),
                str(site_analysis.scoring.grade),
                estimated_rent_mid,
                break_even_orders_day,
                payback_months,
                analysis_json,
                economics_json,
                notes.strip(),
                created_at,
            ),
        )
        conn.commit()

    return SavedSiteDetail(
        id=site_id,
        label=label.strip(),
        city_name=city_name,
        lat=float(site_analysis.location.lat),
        lng=float(site_analysis.location.lng),
        radius_m=int(site_analysis.radius_m),
        business_category=site_analysis.business_category,
        viability_score=float(site_analysis.scoring.viability_score),
        grade=str(site_analysis.scoring.grade),
        estimated_rent_mid=estimated_rent_mid,
        break_even_orders_day=break_even_orders_day,
        payback_months=payback_months,
        notes=notes.strip(),
        created_at=created_at,
        site_analysis=site_analysis,
        unit_economics=unit_economics,
    )


def list_saved_sites(db_path: Optional[Path] = None) -> List[SavedSiteSummary]:
    """Return all saved candidate sites ordered newest-first."""
    if db_path is None and is_postgis_enabled():
        return pg_list_saved_sites()

    target_path = db_path or get_db_path()
    init_shortlist_table(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                id, label, city_name, lat, lng, radius_m, business_category,
                viability_score, grade, estimated_rent_mid, break_even_orders_day,
                payback_months, notes, created_at
            FROM saved_sites
            ORDER BY created_at DESC
            """
        ).fetchall()

    return [
        SavedSiteSummary(
            id=row["id"],
            label=row["label"],
            city_name=row["city_name"],
            lat=row["lat"],
            lng=row["lng"],
            radius_m=row["radius_m"],
            business_category=row["business_category"],
            viability_score=row["viability_score"],
            grade=row["grade"],
            estimated_rent_mid=row["estimated_rent_mid"],
            break_even_orders_day=row["break_even_orders_day"],
            payback_months=row["payback_months"],
            notes=row["notes"] or "",
            created_at=row["created_at"],
        )
        for row in rows
    ]


def get_saved_sites_by_ids(
    site_ids: List[str],
    db_path: Optional[Path] = None,
) -> List[SavedSiteDetail]:
    """Fetch full saved site details matching site_ids, preserving requested order."""
    if not site_ids:
        return []

    if db_path is None and is_postgis_enabled():
        return pg_get_saved_sites_by_ids(site_ids)

    target_path = db_path or get_db_path()
    init_shortlist_table(target_path)

    placeholders = ",".join("?" for _ in site_ids)
    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"""
            SELECT
                id, label, city_name, lat, lng, radius_m, business_category,
                viability_score, grade, estimated_rent_mid, break_even_orders_day,
                payback_months, analysis_json, economics_json, notes, created_at
            FROM saved_sites
            WHERE id IN ({placeholders})
            """,
            tuple(site_ids),
        ).fetchall()

    by_id = {}
    for row in rows:
        site_analysis = SiteAnalyzeResponse.model_validate_json(row["analysis_json"])
        unit_economics = UnitEconomicsResponse.model_validate_json(row["economics_json"])
        by_id[row["id"]] = SavedSiteDetail(
            id=row["id"],
            label=row["label"],
            city_name=row["city_name"],
            lat=row["lat"],
            lng=row["lng"],
            radius_m=row["radius_m"],
            business_category=row["business_category"],
            viability_score=row["viability_score"],
            grade=row["grade"],
            estimated_rent_mid=row["estimated_rent_mid"],
            break_even_orders_day=row["break_even_orders_day"],
            payback_months=row["payback_months"],
            notes=row["notes"] or "",
            created_at=row["created_at"],
            site_analysis=site_analysis,
            unit_economics=unit_economics,
        )

    return [by_id[sid] for sid in site_ids if sid in by_id]


def delete_saved_site(site_id: str, db_path: Optional[Path] = None) -> bool:
    """Delete a shortlisted site by UUID; return True if a row was deleted."""
    if db_path is None and is_postgis_enabled():
        return pg_delete_saved_site(site_id)

    target_path = db_path or get_db_path()
    init_shortlist_table(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        cursor = conn.execute(
            "DELETE FROM saved_sites WHERE id = ?",
            (site_id,),
        )
        conn.commit()
        return cursor.rowcount > 0
