from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional

from app.db.postgis_store import (
    get_pg_cached_scan,
    init_postgis_pool,
    is_postgis_enabled,
    save_pg_cached_scan,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "locentis.db"
DEFAULT_TTL_SECONDS = 24 * 60 * 60


def get_db_path() -> Path:
    """Resolve the SQLite database file path, supporting test overrides via env."""
    override = os.getenv("LOCENTIS_DB_PATH")
    if override:
        return Path(override)
    return DEFAULT_DB_PATH


def init_db(db_path: Optional[Path] = None) -> None:
    """Initialize spatial_cache in PostGIS (when enabled) or SQLite fallback."""
    if db_path is None and is_postgis_enabled():
        init_postgis_pool()
        return

    target_path = db_path or get_db_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(target_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS spatial_cache (
                cache_key TEXT PRIMARY KEY,
                lat_q REAL NOT NULL,
                lng_q REAL NOT NULL,
                radius_m INTEGER NOT NULL,
                business_category TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_spatial_cache_expires
            ON spatial_cache (expires_at)
            """
        )
        conn.commit()


def build_cache_key(
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
    service_mode: str = "walk_in",
    travel_time_min: int = 15,
) -> str:
    """Build a quantized spatial lookup key (~111m grid precision) isolated by mode."""
    lat_q = round(lat, 3)
    lng_q = round(lng, 3)
    if service_mode == "delivery":
        return f"{lat_q:.3f}:{lng_q:.3f}:delivery:{int(travel_time_min)}:{business_category}"
    return f"{lat_q:.3f}:{lng_q:.3f}:{radius_m}:{business_category}"


def get_cached_scan(
    cache_key: str,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Return cached POI payload if present and unexpired; purge expired rows."""
    if db_path is None and is_postgis_enabled():
        return get_pg_cached_scan(cache_key)

    target_path = db_path or get_db_path()
    init_db(target_path)

    now = int(time.time())
    with sqlite3.connect(str(target_path)) as conn:
        row = conn.execute(
            """
            SELECT payload_json, expires_at
            FROM spatial_cache
            WHERE cache_key = ?
            """,
            (cache_key,),
        ).fetchone()

        if row is None:
            return None

        payload_json, expires_at = row
        if expires_at <= now:
            conn.execute(
                "DELETE FROM spatial_cache WHERE cache_key = ?",
                (cache_key,),
            )
            conn.commit()
            return None

    try:
        parsed = json.loads(payload_json)
    except json.JSONDecodeError:
        return None

    return parsed if isinstance(parsed, dict) else None


def save_cached_scan(
    cache_key: str,
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
    payload: Dict[str, Any],
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    db_path: Optional[Path] = None,
) -> None:
    """Store normalized POI scan payload in PostGIS or SQLite with a 24-hour TTL."""
    if db_path is None and is_postgis_enabled():
        save_pg_cached_scan(
            cache_key=cache_key,
            lat=lat,
            lng=lng,
            radius_m=radius_m,
            business_category=business_category,
            payload=payload,
            ttl_seconds=ttl_seconds,
        )
        return

    target_path = db_path or get_db_path()
    init_db(target_path)

    now = int(time.time())
    expires_at = now + ttl_seconds

    with sqlite3.connect(str(target_path)) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO spatial_cache (
                cache_key,
                lat_q,
                lng_q,
                radius_m,
                business_category,
                payload_json,
                created_at,
                expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cache_key,
                round(lat, 3),
                round(lng, 3),
                radius_m,
                business_category,
                json.dumps(payload),
                now,
                expires_at,
            ),
        )
        conn.commit()
