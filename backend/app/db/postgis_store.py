from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.models.auth_schemas import (
    ProjectCreateRequest,
    ProjectSummary,
    ProjectUpdateRequest,
    UserPublic,
)
from app.models.discovery_schemas import HexScoreRecord
from app.models.schemas import (
    SavedSiteDetail,
    SavedSiteSummary,
    SiteAnalyzeResponse,
    UnitEconomicsResponse,
)
from app.services.overpass_service import (
    CATEGORY_TAG_SPECS,
    classify_osm_tags,
    resolve_poi_name,
)

OSM_TAG_COLUMNS: Tuple[str, ...] = (
    "amenity",
    "shop",
    "office",
    "railway",
    "public_transport",
    "highway",
    "leisure",
    "landuse",
)

_pool: Optional[ConnectionPool] = None
_pool_dsn: Optional[str] = None
_schema_initialized_dsn: Optional[str] = None


def get_database_url() -> str:
    """Return configured PostgreSQL/PostGIS DSN if present, otherwise empty string."""
    return os.getenv("DATABASE_URL", "").strip()


def is_postgis_enabled() -> bool:
    """Return True when DATABASE_URL points to a PostgreSQL/PostGIS instance."""
    dsn = get_database_url().lower()
    return dsn.startswith("postgresql://") or dsn.startswith("postgres://")


def _validate_postgres_dsn(dsn: str) -> str:
    cleaned = dsn.strip()
    lowered = cleaned.lower()
    if not (lowered.startswith("postgresql://") or lowered.startswith("postgres://")):
        raise ValueError(
            "DATABASE_URL must start with 'postgresql://' or 'postgres://' for PostGIS mode."
        )
    return cleaned


def init_postgis_pool(
    dsn: Optional[str] = None,
    initialize_schema: bool = True,
) -> ConnectionPool:
    """Initialize the global psycopg ConnectionPool and optionally ensure PostGIS schema."""
    global _pool, _pool_dsn, _schema_initialized_dsn

    target_dsn = _validate_postgres_dsn(dsn if dsn is not None else get_database_url())

    if _pool is not None and _pool_dsn != target_dsn:
        close_postgis_pool()

    if _pool is None:
        _pool = ConnectionPool(
            conninfo=target_dsn,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row},
            open=True,
        )
        _pool_dsn = target_dsn

    if initialize_schema and _schema_initialized_dsn != target_dsn:
        init_postgis_schema(_pool)
        _schema_initialized_dsn = target_dsn

    return _pool


def get_postgis_pool() -> ConnectionPool:
    """Return the active PostGIS connection pool, initializing lazily if needed."""
    current_dsn = get_database_url()
    if _pool is None or _pool_dsn != current_dsn:
        return init_postgis_pool(dsn=current_dsn, initialize_schema=True)
    return _pool


def close_postgis_pool() -> None:
    """Close the active psycopg ConnectionPool and reset cached connection state."""
    global _pool, _pool_dsn, _schema_initialized_dsn

    if _pool is not None:
        _pool.close()

    _pool = None
    _pool_dsn = None
    _schema_initialized_dsn = None


def init_postgis_schema(pool: Optional[ConnectionPool] = None) -> None:
    """Create the PostGIS extension and Locentis spatial/persistence tables and indexes."""
    target_pool = pool or get_postgis_pool()

    statements = (
        "CREATE EXTENSION IF NOT EXISTS postgis;",
        """
        CREATE TABLE IF NOT EXISTS osm_pois (
            osm_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            osm_type TEXT NOT NULL,
            amenity TEXT,
            shop TEXT,
            office TEXT,
            railway TEXT,
            public_transport TEXT,
            highway TEXT,
            leisure TEXT,
            landuse TEXT,
            tags_json JSONB NOT NULL DEFAULT '{}'::jsonb,
            city_slug TEXT NOT NULL,
            lat DOUBLE PRECISION NOT NULL,
            lng DOUBLE PRECISION NOT NULL,
            geom GEOGRAPHY(Point, 4326) NOT NULL,
            snapshot_source TEXT NOT NULL DEFAULT 'geofabrik-india',
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_osm_pois_geom ON osm_pois USING GIST (geom);",
        "CREATE INDEX IF NOT EXISTS idx_osm_pois_city_slug ON osm_pois (city_slug);",
        """
        CREATE TABLE IF NOT EXISTS spatial_cache (
            cache_key TEXT PRIMARY KEY,
            lat_q DOUBLE PRECISION NOT NULL,
            lng_q DOUBLE PRECISION NOT NULL,
            radius_m INTEGER NOT NULL,
            business_category TEXT NOT NULL,
            payload_json JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at TIMESTAMPTZ NOT NULL
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_spatial_cache_expires ON spatial_cache (expires_at);",
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);",
        """
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            city_slug TEXT,
            default_category TEXT,
            target_monthly_rent_inr DOUBLE PRECISION,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_projects_user ON projects (user_id, updated_at DESC);",
        """
        CREATE TABLE IF NOT EXISTS saved_sites (
            id TEXT PRIMARY KEY,
            user_id TEXT,
            project_id TEXT,
            label TEXT NOT NULL,
            city_name TEXT NOT NULL,
            lat DOUBLE PRECISION NOT NULL,
            lng DOUBLE PRECISION NOT NULL,
            radius_m INTEGER NOT NULL,
            business_category TEXT NOT NULL,
            viability_score DOUBLE PRECISION NOT NULL,
            grade TEXT NOT NULL,
            estimated_rent_mid DOUBLE PRECISION NOT NULL,
            break_even_orders_day DOUBLE PRECISION NOT NULL,
            payback_months DOUBLE PRECISION,
            analysis_json JSONB NOT NULL,
            economics_json JSONB NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL
        );
        """,
        "ALTER TABLE saved_sites ADD COLUMN IF NOT EXISTS user_id TEXT;",
        "ALTER TABLE saved_sites ADD COLUMN IF NOT EXISTS project_id TEXT;",
        "CREATE INDEX IF NOT EXISTS idx_saved_sites_created ON saved_sites (created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_saved_sites_user_project ON saved_sites (user_id, project_id, created_at DESC);",
        """
        CREATE TABLE IF NOT EXISTS worldpop_cells (
            cell_id TEXT PRIMARY KEY,
            city_slug TEXT NOT NULL,
            lat DOUBLE PRECISION NOT NULL,
            lng DOUBLE PRECISION NOT NULL,
            geom GEOGRAPHY(Point, 4326) NOT NULL,
            population DOUBLE PRECISION NOT NULL,
            cell_area_sqkm DOUBLE PRECISION NOT NULL DEFAULT 1.0,
            dataset_year INTEGER NOT NULL DEFAULT 2020,
            source TEXT NOT NULL DEFAULT 'worldpop-ind-1km'
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_worldpop_cells_geom ON worldpop_cells USING GIST (geom);",
        "CREATE INDEX IF NOT EXISTS idx_worldpop_cells_city_slug ON worldpop_cells (city_slug);",
        """
        CREATE TABLE IF NOT EXISTS h3_hex_scores (
            hex_id TEXT NOT NULL,
            city_slug TEXT NOT NULL,
            business_category TEXT NOT NULL,
            service_mode TEXT NOT NULL,
            resolution INTEGER NOT NULL DEFAULT 8,
            center_lat DOUBLE PRECISION NOT NULL,
            center_lng DOUBLE PRECISION NOT NULL,
            boundary_geojson JSONB NOT NULL,
            locality_label TEXT NOT NULL,
            viability_score DOUBLE PRECISION NOT NULL,
            grade TEXT NOT NULL,
            confidence TEXT NOT NULL,
            sub_scores_json JSONB NOT NULL,
            estimated_rent_low DOUBLE PRECISION NOT NULL,
            estimated_rent_mid DOUBLE PRECISION NOT NULL,
            estimated_rent_high DOUBLE PRECISION NOT NULL,
            default_area_sqft INTEGER NOT NULL,
            estimated_monthly_rent_inr DOUBLE PRECISION NOT NULL,
            estimated_setup_capex_inr DOUBLE PRECISION NOT NULL,
            competitor_count INTEGER NOT NULL,
            anchor_count INTEGER NOT NULL,
            complementary_count INTEGER NOT NULL,
            population_density_per_sqkm INTEGER NOT NULL,
            estimated_population INTEGER NOT NULL,
            cluster_state TEXT NOT NULL,
            agglomeration_bonus DOUBLE PRECISION NOT NULL,
            reasons_json JSONB NOT NULL,
            risks_json JSONB NOT NULL,
            geom GEOGRAPHY(Point, 4326) NOT NULL,
            computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (hex_id, business_category, service_mode)
        );
        """,
        "CREATE INDEX IF NOT EXISTS idx_h3_hex_scores_city_cat ON h3_hex_scores (city_slug, business_category, service_mode);",
        "CREATE INDEX IF NOT EXISTS idx_h3_hex_scores_geom ON h3_hex_scores USING GIST (geom);",
    )

    with target_pool.connection() as conn:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
        conn.commit()


def _parse_json_field(raw: Any) -> Any:
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


def _format_iso_timestamp(raw: Any) -> str:
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    return str(raw)


def _normalize_poi_record(record: Dict[str, Any]) -> Tuple[Any, ...]:
    raw_tags = _parse_json_field(record.get("tags_json"))
    tags: Dict[str, Any] = dict(raw_tags) if isinstance(raw_tags, dict) else {}

    col_values: Dict[str, Optional[str]] = {}
    for col in OSM_TAG_COLUMNS:
        raw_val = record.get(col)
        if raw_val is None:
            raw_val = tags.get(col)
        col_val = str(raw_val).strip() if isinstance(raw_val, str) and raw_val.strip() else None
        col_values[col] = col_val
        if col_val and col not in tags:
            tags[col] = col_val

    osm_type = str(record.get("osm_type") or "").strip()
    if not osm_type:
        for col in OSM_TAG_COLUMNS:
            if col_values[col]:
                osm_type = f"{col}:{col_values[col]}"
                break
        if not osm_type:
            osm_type = "poi:unknown"

    raw_name = record.get("name")
    name = (
        raw_name.strip()
        if isinstance(raw_name, str) and raw_name.strip()
        else resolve_poi_name(tags, osm_type)
    )

    lat = float(record["lat"])
    lng = float(record["lng"])
    city_slug = str(record.get("city_slug") or "india").strip().lower()
    snapshot_source = str(record.get("snapshot_source") or "geofabrik-india").strip()

    return (
        str(record["osm_id"]),
        name,
        osm_type,
        col_values["amenity"],
        col_values["shop"],
        col_values["office"],
        col_values["railway"],
        col_values["public_transport"],
        col_values["highway"],
        col_values["leisure"],
        col_values["landuse"],
        Jsonb(tags),
        city_slug,
        lat,
        lng,
        lng,
        lat,
        snapshot_source,
    )


def upsert_osm_pois(records: Sequence[Dict[str, Any]]) -> int:
    """Bulk-upsert normalized OSM POI records into PostgreSQL/PostGIS."""
    if not records:
        return 0

    rows = [_normalize_poi_record(rec) for rec in records]
    sql = """
        INSERT INTO osm_pois (
            osm_id,
            name,
            osm_type,
            amenity,
            shop,
            office,
            railway,
            public_transport,
            highway,
            leisure,
            landuse,
            tags_json,
            city_slug,
            lat,
            lng,
            geom,
            snapshot_source,
            ingested_at
        )
        VALUES (
            %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
            %s,
            NOW()
        )
        ON CONFLICT (osm_id) DO UPDATE SET
            name = EXCLUDED.name,
            osm_type = EXCLUDED.osm_type,
            amenity = EXCLUDED.amenity,
            shop = EXCLUDED.shop,
            office = EXCLUDED.office,
            railway = EXCLUDED.railway,
            public_transport = EXCLUDED.public_transport,
            highway = EXCLUDED.highway,
            leisure = EXCLUDED.leisure,
            landuse = EXCLUDED.landuse,
            tags_json = EXCLUDED.tags_json,
            city_slug = EXCLUDED.city_slug,
            lat = EXCLUDED.lat,
            lng = EXCLUDED.lng,
            geom = EXCLUDED.geom,
            snapshot_source = EXCLUDED.snapshot_source,
            ingested_at = NOW();
    """

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)
        conn.commit()
    return len(rows)


def _extract_row_tags(row: Dict[str, Any]) -> Dict[str, Any]:
    raw_tags = _parse_json_field(row.get("tags_json"))
    tags: Dict[str, Any] = dict(raw_tags) if isinstance(raw_tags, dict) else {}

    for col in OSM_TAG_COLUMNS:
        col_val = row.get(col)
        if isinstance(col_val, str) and col_val.strip() and col not in tags:
            tags[col] = col_val.strip()
    return tags


def _classify_postgis_rows(
    rows: List[Dict[str, Any]],
    business_category: str,
) -> Dict[str, List[Dict[str, Any]]]:
    buckets: Dict[str, List[Dict[str, Any]]] = {
        "competitors": [],
        "demand_anchors": [],
        "complementary": [],
    }
    for row in rows:
        tags = _extract_row_tags(row)
        classification = classify_osm_tags(tags, business_category)
        if classification is None:
            continue

        bucket, resolved_osm_type = classification
        raw_name = row.get("name")
        name = (
            raw_name.strip()
            if isinstance(raw_name, str) and raw_name.strip()
            else resolve_poi_name(tags, resolved_osm_type)
        )
        poi_id = str(row["osm_id"])
        buckets[bucket].append(
            {
                "id": poi_id,
                "name": name,
                "bucket": bucket,
                "osm_type": resolved_osm_type,
                "lat": round(float(row["lat"]), 6),
                "lng": round(float(row["lng"]), 6),
                "distance_m": round(float(row["distance_m"]), 1),
            }
        )

    for items in buckets.values():
        items.sort(key=lambda poi: (poi["distance_m"], poi["id"]))

    return buckets


def query_postgis_pois(
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """Query ingested osm_pois via PostGIS ST_DWithin and ST_Distance, returning bucketed POIs or None."""
    if business_category not in CATEGORY_TAG_SPECS:
        raise ValueError(f"Unsupported business_category: {business_category}")

    sql = """
        SELECT
            osm_id,
            name,
            osm_type,
            amenity,
            shop,
            office,
            railway,
            public_transport,
            highway,
            leisure,
            landuse,
            tags_json,
            lat,
            lng,
            ST_Distance(
                geom,
                ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
            ) AS distance_m
        FROM osm_pois
        WHERE ST_DWithin(
            geom,
            ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
            %s
        )
        ORDER BY distance_m ASC, osm_id ASC;
    """
    params = (float(lng), float(lat), float(lng), float(lat), float(radius_m))

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

    if not rows:
        return None

    return _classify_postgis_rows(rows, business_category)


def query_postgis_pois_in_polygon(
    lat: float,
    lng: float,
    polygon_geojson: Dict[str, Any],
    business_category: str,
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """Query ingested osm_pois inside a GeoJSON polygon via PostGIS ST_Covers."""
    if business_category not in CATEGORY_TAG_SPECS:
        raise ValueError(f"Unsupported business_category: {business_category}")

    sql = """
        SELECT
            osm_id,
            name,
            osm_type,
            amenity,
            shop,
            office,
            railway,
            public_transport,
            highway,
            leisure,
            landuse,
            tags_json,
            lat,
            lng,
            ST_Distance(
                geom,
                ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
            ) AS distance_m
        FROM osm_pois
        WHERE ST_Covers(
            ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)::geography,
            geom
        )
        ORDER BY distance_m ASC, osm_id ASC;
    """
    params = (float(lng), float(lat), json.dumps(polygon_geojson))

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

    if not rows:
        return None

    return _classify_postgis_rows(rows, business_category)


def get_ingested_city_stats() -> Dict[str, int]:
    """Return {city_slug: poi_count} across ingested osm_pois rows."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT city_slug, COUNT(*) AS poi_count
                FROM osm_pois
                GROUP BY city_slug
                ORDER BY city_slug ASC;
                """
            )
            rows = cur.fetchall()

    return {str(row["city_slug"]): int(row["poi_count"]) for row in rows}


def has_ingested_city(city_slug: str) -> bool:
    """Return True if at least one ingested POI exists in osm_pois for city_slug."""
    slug = city_slug.strip().lower()
    if not slug:
        return False

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 AS present FROM osm_pois WHERE city_slug = %s LIMIT 1;",
                (slug,),
            )
            row = cur.fetchone()
    return row is not None


def upsert_worldpop_cells(records: Sequence[Dict[str, Any]]) -> int:
    """Bulk-upsert ~1km WorldPop population grid cells into PostgreSQL/PostGIS."""
    if not records:
        return 0

    rows = [
        (
            str(rec["cell_id"]),
            str(rec["city_slug"]).strip().lower(),
            float(rec["lat"]),
            float(rec["lng"]),
            float(rec["lng"]),
            float(rec["lat"]),
            float(rec["population"]),
            float(rec.get("cell_area_sqkm", 1.0)),
            int(rec.get("dataset_year", 2020)),
            str(rec.get("source", "worldpop-ind-1km")).strip(),
        )
        for rec in records
    ]

    sql = """
        INSERT INTO worldpop_cells (
            cell_id,
            city_slug,
            lat,
            lng,
            geom,
            population,
            cell_area_sqkm,
            dataset_year,
            source
        )
        VALUES (
            %s, %s, %s, %s,
            ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
            %s, %s, %s, %s
        )
        ON CONFLICT (cell_id) DO UPDATE SET
            city_slug = EXCLUDED.city_slug,
            lat = EXCLUDED.lat,
            lng = EXCLUDED.lng,
            geom = EXCLUDED.geom,
            population = EXCLUDED.population,
            cell_area_sqkm = EXCLUDED.cell_area_sqkm,
            dataset_year = EXCLUDED.dataset_year,
            source = EXCLUDED.source;
    """

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)
        conn.commit()
    return len(rows)


def query_worldpop_in_radius(
    lat: float,
    lng: float,
    radius_m: int,
) -> Dict[str, Any]:
    """Aggregate WorldPop population cells within radius_m using PostGIS ST_DWithin."""
    sql = """
        SELECT
            COALESCE(SUM(population), 0.0) AS total_population,
            COALESCE(SUM(cell_area_sqkm), 0.0) AS sampled_area_sqkm,
            COUNT(*) AS cells_sampled
        FROM worldpop_cells
        WHERE ST_DWithin(
            geom,
            ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
            %s
        );
    """
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (float(lng), float(lat), float(radius_m)))
            row = cur.fetchone() or {}

    return {
        "total_population": float(row.get("total_population") or 0.0),
        "sampled_area_sqkm": float(row.get("sampled_area_sqkm") or 0.0),
        "cells_sampled": int(row.get("cells_sampled") or 0),
    }


def query_worldpop_in_polygon(polygon_geojson: Dict[str, Any]) -> Dict[str, Any]:
    """Aggregate WorldPop population cells inside a GeoJSON polygon using ST_Covers."""
    sql = """
        SELECT
            COALESCE(SUM(population), 0.0) AS total_population,
            COALESCE(SUM(cell_area_sqkm), 0.0) AS sampled_area_sqkm,
            COUNT(*) AS cells_sampled
        FROM worldpop_cells
        WHERE ST_Covers(
            ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)::geography,
            geom
        );
    """
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (json.dumps(polygon_geojson),))
            row = cur.fetchone() or {}

    return {
        "total_population": float(row.get("total_population") or 0.0),
        "sampled_area_sqkm": float(row.get("sampled_area_sqkm") or 0.0),
        "cells_sampled": int(row.get("cells_sampled") or 0),
    }


def get_worldpop_city_stats() -> Dict[str, int]:
    """Return {city_slug: cell_count} across ingested worldpop_cells rows."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT city_slug, COUNT(*) AS cell_count
                FROM worldpop_cells
                GROUP BY city_slug
                ORDER BY city_slug ASC;
                """
            )
            rows = cur.fetchall()

    return {str(row["city_slug"]): int(row["cell_count"]) for row in rows}


def get_pg_cached_scan(cache_key: str) -> Optional[Dict[str, Any]]:
    """Fetch cached POI scan payload from PostgreSQL if present and unexpired."""
    pool = get_postgis_pool()
    now = datetime.now(timezone.utc)

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT payload_json, expires_at
                FROM spatial_cache
                WHERE cache_key = %s;
                """,
                (cache_key,),
            )
            row = cur.fetchone()
            if row is None:
                return None

            expires_at = row["expires_at"]
            if isinstance(expires_at, datetime):
                expires_dt = (
                    expires_at
                    if expires_at.tzinfo is not None
                    else expires_at.replace(tzinfo=timezone.utc)
                )
            else:
                expires_dt = datetime.fromisoformat(str(expires_at))
                if expires_dt.tzinfo is None:
                    expires_dt = expires_dt.replace(tzinfo=timezone.utc)

            if expires_dt <= now:
                cur.execute("DELETE FROM spatial_cache WHERE cache_key = %s;", (cache_key,))
                conn.commit()
                return None

    parsed = _parse_json_field(row["payload_json"])
    return parsed if isinstance(parsed, dict) else None


def save_pg_cached_scan(
    cache_key: str,
    lat: float,
    lng: float,
    radius_m: int,
    business_category: str,
    payload: Dict[str, Any],
    ttl_seconds: int,
) -> None:
    """Upsert normalized spatial scan payload into PostgreSQL spatial_cache."""
    pool = get_postgis_pool()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=ttl_seconds)

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO spatial_cache (
                    cache_key,
                    lat_q,
                    lng_q,
                    radius_m,
                    business_category,
                    payload_json,
                    created_at,
                    expires_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (cache_key) DO UPDATE SET
                    lat_q = EXCLUDED.lat_q,
                    lng_q = EXCLUDED.lng_q,
                    radius_m = EXCLUDED.radius_m,
                    business_category = EXCLUDED.business_category,
                    payload_json = EXCLUDED.payload_json,
                    created_at = EXCLUDED.created_at,
                    expires_at = EXCLUDED.expires_at;
                """,
                (
                    cache_key,
                    round(lat, 3),
                    round(lng, 3),
                    radius_m,
                    business_category,
                    Jsonb(payload),
                    now,
                    expires_at,
                ),
            )
        conn.commit()


def pg_save_site(
    label: str,
    site_analysis: SiteAnalyzeResponse,
    unit_economics: UnitEconomicsResponse,
    notes: str = "",
    user_id: Optional[str] = None,
    project_id: Optional[str] = None,
) -> SavedSiteDetail:
    """Persist a scanned site and its unit economics in PostgreSQL saved_sites."""
    site_id = str(uuid.uuid4())
    created_at_dt = datetime.now(timezone.utc)
    created_at = created_at_dt.isoformat()
    city_name = (site_analysis.location.city_name or "Indian Market Site").strip()
    rent_estimate = site_analysis.scoring.estimated_rent_inr_sqft
    estimated_rent_mid = float(
        rent_estimate.effective_rent_inr_sqft
        if rent_estimate.effective_rent_inr_sqft is not None
        else rent_estimate.mid
    )
    break_even_orders_day = float(unit_economics.break_even_orders_per_day)
    payback_months = unit_economics.scenarios["base"].payback_months

    analysis_payload = site_analysis.model_dump(mode="json")
    economics_payload = unit_economics.model_dump(mode="json")

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO saved_sites (
                    id, user_id, project_id, label, city_name, lat, lng, radius_m, business_category,
                    viability_score, grade, estimated_rent_mid, break_even_orders_day,
                    payback_months, analysis_json, economics_json, notes, created_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s
                );
                """,
                (
                    site_id,
                    user_id,
                    project_id,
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
                    Jsonb(analysis_payload),
                    Jsonb(economics_payload),
                    notes.strip(),
                    created_at_dt,
                ),
            )
        conn.commit()

    return SavedSiteDetail(
        id=site_id,
        user_id=user_id,
        project_id=project_id,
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


def pg_list_saved_sites(
    user_id: Optional[str] = None,
    project_id: Optional[str] = None,
) -> List[SavedSiteSummary]:
    """Return tenant-isolated candidate sites from PostgreSQL ordered newest-first."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if user_id is None:
                cur.execute(
                    """
                    SELECT
                        id, user_id, project_id, label, city_name, lat, lng, radius_m, business_category,
                        viability_score, grade, estimated_rent_mid, break_even_orders_day,
                        payback_months, notes, created_at
                    FROM saved_sites
                    WHERE user_id IS NULL
                    ORDER BY created_at DESC;
                    """
                )
            elif project_id is not None:
                cur.execute(
                    """
                    SELECT
                        id, user_id, project_id, label, city_name, lat, lng, radius_m, business_category,
                        viability_score, grade, estimated_rent_mid, break_even_orders_day,
                        payback_months, notes, created_at
                    FROM saved_sites
                    WHERE user_id = %s AND project_id = %s
                    ORDER BY created_at DESC;
                    """,
                    (user_id, project_id),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        id, user_id, project_id, label, city_name, lat, lng, radius_m, business_category,
                        viability_score, grade, estimated_rent_mid, break_even_orders_day,
                        payback_months, notes, created_at
                    FROM saved_sites
                    WHERE user_id = %s
                    ORDER BY created_at DESC;
                    """,
                    (user_id,),
                )
            rows = cur.fetchall()

    return [
        SavedSiteSummary(
            id=row["id"],
            user_id=row.get("user_id"),
            project_id=row.get("project_id"),
            label=row["label"],
            city_name=row["city_name"],
            lat=float(row["lat"]),
            lng=float(row["lng"]),
            radius_m=int(row["radius_m"]),
            business_category=row["business_category"],
            viability_score=float(row["viability_score"]),
            grade=row["grade"],
            estimated_rent_mid=float(row["estimated_rent_mid"]),
            break_even_orders_day=float(row["break_even_orders_day"]),
            payback_months=row["payback_months"],
            notes=row["notes"] or "",
            created_at=_format_iso_timestamp(row["created_at"]),
        )
        for row in rows
    ]


def pg_get_saved_sites_by_ids(
    site_ids: List[str],
    user_id: Optional[str] = None,
) -> List[SavedSiteDetail]:
    """Fetch full tenant-scoped saved site details from PostgreSQL in requested order."""
    if not site_ids:
        return []

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if user_id is None:
                cur.execute(
                    """
                    SELECT
                        id, user_id, project_id, label, city_name, lat, lng, radius_m, business_category,
                        viability_score, grade, estimated_rent_mid, break_even_orders_day,
                        payback_months, analysis_json, economics_json, notes, created_at
                    FROM saved_sites
                    WHERE id = ANY(%s) AND user_id IS NULL;
                    """,
                    (site_ids,),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        id, user_id, project_id, label, city_name, lat, lng, radius_m, business_category,
                        viability_score, grade, estimated_rent_mid, break_even_orders_day,
                        payback_months, analysis_json, economics_json, notes, created_at
                    FROM saved_sites
                    WHERE id = ANY(%s) AND user_id = %s;
                    """,
                    (site_ids, user_id),
                )
            rows = cur.fetchall()

    by_id: Dict[str, SavedSiteDetail] = {}
    for row in rows:
        raw_analysis = _parse_json_field(row["analysis_json"])
        raw_economics = _parse_json_field(row["economics_json"])
        by_id[row["id"]] = SavedSiteDetail(
            id=row["id"],
            user_id=row.get("user_id"),
            project_id=row.get("project_id"),
            label=row["label"],
            city_name=row["city_name"],
            lat=float(row["lat"]),
            lng=float(row["lng"]),
            radius_m=int(row["radius_m"]),
            business_category=row["business_category"],
            viability_score=float(row["viability_score"]),
            grade=row["grade"],
            estimated_rent_mid=float(row["estimated_rent_mid"]),
            break_even_orders_day=float(row["break_even_orders_day"]),
            payback_months=row["payback_months"],
            notes=row["notes"] or "",
            created_at=_format_iso_timestamp(row["created_at"]),
            site_analysis=SiteAnalyzeResponse.model_validate(raw_analysis),
            unit_economics=UnitEconomicsResponse.model_validate(raw_economics),
        )

    return [by_id[sid] for sid in site_ids if sid in by_id]


def pg_delete_saved_site(site_id: str, user_id: Optional[str] = None) -> bool:
    """Delete a tenant-scoped shortlisted site from PostgreSQL by ID."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if user_id is None:
                cur.execute(
                    "DELETE FROM saved_sites WHERE id = %s AND user_id IS NULL;",
                    (site_id,),
                )
            else:
                cur.execute(
                    "DELETE FROM saved_sites WHERE id = %s AND user_id = %s;",
                    (site_id, user_id),
                )
            deleted = (cur.rowcount or 0) > 0
        conn.commit()
    return deleted


def pg_create_user(name: str, email: str, password_hash: str) -> UserPublic:
    """Insert a registered user in PostgreSQL, raising ValueError on duplicate email."""
    user_id = str(uuid.uuid4())
    created_dt = datetime.now(timezone.utc)
    normalized_email = email.strip().lower()

    pool = get_postgis_pool()
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (id, name, email, password_hash, created_at)
                    VALUES (%s, %s, %s, %s, %s);
                    """,
                    (user_id, name.strip(), normalized_email, password_hash, created_dt),
                )
            conn.commit()
    except UniqueViolation as exc:
        raise ValueError("An account with this email already exists.") from exc

    return UserPublic(
        id=user_id,
        name=name.strip(),
        email=normalized_email,
        created_at=created_dt.isoformat(),
    )


def pg_get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Fetch user record (including password_hash) by lowercase email from PostgreSQL."""
    normalized_email = email.strip().lower()
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, email, password_hash, created_at
                FROM users
                WHERE email = %s
                LIMIT 1;
                """,
                (normalized_email,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "email": str(row["email"]),
        "password_hash": str(row["password_hash"]),
        "created_at": _format_iso_timestamp(row["created_at"]),
    }


def pg_get_user_by_id(user_id: str) -> Optional[UserPublic]:
    """Fetch public user profile by user ID from PostgreSQL."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, email, created_at
                FROM users
                WHERE id = %s
                LIMIT 1;
                """,
                (user_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return UserPublic(
        id=str(row["id"]),
        name=str(row["name"]),
        email=str(row["email"]),
        created_at=_format_iso_timestamp(row["created_at"]),
    )


def _pg_row_to_project(row: Dict[str, Any]) -> ProjectSummary:
    return ProjectSummary(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        name=str(row["name"]),
        description=str(row["description"] or ""),
        city_slug=row.get("city_slug"),
        default_category=row.get("default_category"),
        target_monthly_rent_inr=(
            float(row["target_monthly_rent_inr"])
            if row.get("target_monthly_rent_inr") is not None
            else None
        ),
        site_count=int(row.get("site_count") or 0),
        created_at=_format_iso_timestamp(row["created_at"]),
        updated_at=_format_iso_timestamp(row["updated_at"]),
    )


def pg_create_project(user_id: str, req: ProjectCreateRequest) -> ProjectSummary:
    """Create a saved expansion project scoped to user_id in PostgreSQL."""
    project_id = str(uuid.uuid4())
    now_dt = datetime.now(timezone.utc)
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO projects (
                    id, user_id, name, description, city_slug,
                    default_category, target_monthly_rent_inr,
                    created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    project_id,
                    user_id,
                    req.name,
                    req.description,
                    req.city_slug,
                    req.default_category,
                    req.target_monthly_rent_inr,
                    now_dt,
                    now_dt,
                ),
            )
        conn.commit()

    return ProjectSummary(
        id=project_id,
        user_id=user_id,
        name=req.name,
        description=req.description,
        city_slug=req.city_slug,
        default_category=req.default_category,
        target_monthly_rent_inr=req.target_monthly_rent_inr,
        site_count=0,
        created_at=now_dt.isoformat(),
        updated_at=now_dt.isoformat(),
    )


def pg_list_projects(user_id: str) -> List[ProjectSummary]:
    """List projects owned by user_id with scoped shortlisted site counts."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    p.id, p.user_id, p.name, p.description, p.city_slug,
                    p.default_category, p.target_monthly_rent_inr,
                    p.created_at, p.updated_at,
                    COUNT(s.id) AS site_count
                FROM projects p
                LEFT JOIN saved_sites s
                  ON s.project_id = p.id AND s.user_id = p.user_id
                WHERE p.user_id = %s
                GROUP BY p.id
                ORDER BY p.updated_at DESC, p.created_at DESC;
                """,
                (user_id,),
            )
            rows = cur.fetchall()
    return [_pg_row_to_project(row) for row in rows]


def pg_get_project(project_id: str, user_id: str) -> Optional[ProjectSummary]:
    """Fetch one project strictly owned by user_id in PostgreSQL."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    p.id, p.user_id, p.name, p.description, p.city_slug,
                    p.default_category, p.target_monthly_rent_inr,
                    p.created_at, p.updated_at,
                    COUNT(s.id) AS site_count
                FROM projects p
                LEFT JOIN saved_sites s
                  ON s.project_id = p.id AND s.user_id = p.user_id
                WHERE p.id = %s AND p.user_id = %s
                GROUP BY p.id
                LIMIT 1;
                """,
                (project_id, user_id),
            )
            row = cur.fetchone()
    return _pg_row_to_project(row) if row is not None else None


def pg_update_project(
    project_id: str,
    user_id: str,
    req: ProjectUpdateRequest,
) -> Optional[ProjectSummary]:
    """Partially update an owned project in PostgreSQL and return updated summary."""
    updates: Dict[str, Any] = {}
    for field in (
        "name",
        "description",
        "city_slug",
        "default_category",
        "target_monthly_rent_inr",
    ):
        if field in req.model_fields_set:
            updates[field] = getattr(req, field)

    if not updates:
        return pg_get_project(project_id, user_id)

    now_dt = datetime.now(timezone.utc)
    set_clauses = [f"{col} = %s" for col in updates.keys()]
    set_clauses.append("updated_at = %s")
    params: List[Any] = list(updates.values()) + [now_dt, project_id, user_id]

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE projects
                SET {", ".join(set_clauses)}
                WHERE id = %s AND user_id = %s;
                """,
                tuple(params),
            )
            updated = (cur.rowcount or 0) > 0
        conn.commit()

    if not updated:
        return None
    return pg_get_project(project_id, user_id)


def pg_delete_project(project_id: str, user_id: str) -> bool:
    """Unassign scoped saved_sites and delete an owned project in PostgreSQL."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE saved_sites
                SET project_id = NULL
                WHERE project_id = %s AND user_id = %s;
                """,
                (project_id, user_id),
            )
            cur.execute(
                "DELETE FROM projects WHERE id = %s AND user_id = %s;",
                (project_id, user_id),
            )
            deleted = (cur.rowcount or 0) > 0
        conn.commit()
    return deleted


def fetch_city_osm_pois(city_slug: str) -> List[Dict[str, Any]]:
    """Fetch all ingested OSM POIs for a city_slug from PostgreSQL for grid scoring."""
    slug = city_slug.strip().lower()
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    osm_id, name, osm_type,
                    amenity, shop, office, railway, public_transport,
                    highway, leisure, landuse, tags_json,
                    city_slug, lat, lng
                FROM osm_pois
                WHERE city_slug = %s;
                """,
                (slug,),
            )
            return list(cur.fetchall())


def fetch_city_worldpop_cells(city_slug: str) -> List[Dict[str, Any]]:
    """Fetch all ingested WorldPop cells for a city_slug from PostgreSQL."""
    slug = city_slug.strip().lower()
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    cell_id, city_slug, lat, lng,
                    population, cell_area_sqkm, dataset_year, source
                FROM worldpop_cells
                WHERE city_slug = %s;
                """,
                (slug,),
            )
            return list(cur.fetchall())


def _pg_row_to_hex_record(row: Dict[str, Any]) -> HexScoreRecord:
    return HexScoreRecord(
        hex_id=str(row["hex_id"]),
        city_slug=str(row["city_slug"]),
        business_category=row["business_category"],
        service_mode=row["service_mode"],
        resolution=int(row["resolution"]),
        center_lat=float(row["center_lat"]),
        center_lng=float(row["center_lng"]),
        boundary_geojson=_parse_json_field(row["boundary_geojson"]),
        locality_label=str(row["locality_label"]),
        viability_score=float(row["viability_score"]),
        grade=str(row["grade"]),
        confidence=str(row["confidence"]),
        sub_scores=_parse_json_field(row["sub_scores_json"]),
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
        reasons=list(_parse_json_field(row["reasons_json"]) or []),
        risks=list(_parse_json_field(row["risks_json"]) or []),
        computed_at=_format_iso_timestamp(row["computed_at"]),
    )


def pg_upsert_hex_scores(records: Sequence[HexScoreRecord]) -> int:
    """Batch upsert precomputed H3 hex scores into PostgreSQL/PostGIS."""
    if not records:
        return 0

    rows: List[Tuple[Any, ...]] = []
    for rec in records:
        computed_dt = datetime.fromisoformat(rec.computed_at.replace("Z", "+00:00"))
        rows.append(
            (
                rec.hex_id,
                rec.city_slug.strip().lower(),
                rec.business_category,
                rec.service_mode,
                int(rec.resolution),
                float(rec.center_lat),
                float(rec.center_lng),
                Jsonb(rec.boundary_geojson),
                rec.locality_label,
                float(rec.viability_score),
                rec.grade,
                rec.confidence,
                Jsonb(rec.sub_scores),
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
                Jsonb(rec.reasons),
                Jsonb(rec.risks),
                float(rec.center_lng),
                float(rec.center_lat),
                computed_dt,
            )
        )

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
            geom, computed_at
        )
        VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s,
            %s, %s, %s, %s,
            ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
            %s
        )
        ON CONFLICT (hex_id, business_category, service_mode) DO UPDATE SET
            city_slug = EXCLUDED.city_slug,
            resolution = EXCLUDED.resolution,
            center_lat = EXCLUDED.center_lat,
            center_lng = EXCLUDED.center_lng,
            boundary_geojson = EXCLUDED.boundary_geojson,
            locality_label = EXCLUDED.locality_label,
            viability_score = EXCLUDED.viability_score,
            grade = EXCLUDED.grade,
            confidence = EXCLUDED.confidence,
            sub_scores_json = EXCLUDED.sub_scores_json,
            estimated_rent_low = EXCLUDED.estimated_rent_low,
            estimated_rent_mid = EXCLUDED.estimated_rent_mid,
            estimated_rent_high = EXCLUDED.estimated_rent_high,
            default_area_sqft = EXCLUDED.default_area_sqft,
            estimated_monthly_rent_inr = EXCLUDED.estimated_monthly_rent_inr,
            estimated_setup_capex_inr = EXCLUDED.estimated_setup_capex_inr,
            competitor_count = EXCLUDED.competitor_count,
            anchor_count = EXCLUDED.anchor_count,
            complementary_count = EXCLUDED.complementary_count,
            population_density_per_sqkm = EXCLUDED.population_density_per_sqkm,
            estimated_population = EXCLUDED.estimated_population,
            cluster_state = EXCLUDED.cluster_state,
            agglomeration_bonus = EXCLUDED.agglomeration_bonus,
            reasons_json = EXCLUDED.reasons_json,
            risks_json = EXCLUDED.risks_json,
            geom = EXCLUDED.geom,
            computed_at = EXCLUDED.computed_at;
    """

    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)
        conn.commit()
    return len(rows)


def pg_query_hex_scores(
    city_slug: str,
    business_category: str,
    service_mode: Optional[str] = None,
) -> List[HexScoreRecord]:
    """Query precomputed H3 hex scores from PostgreSQL ordered by viability descending."""
    slug = city_slug.strip().lower()
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if service_mode is not None:
                cur.execute(
                    """
                    SELECT
                        hex_id, city_slug, business_category, service_mode, resolution,
                        center_lat, center_lng, boundary_geojson, locality_label,
                        viability_score, grade, confidence, sub_scores_json,
                        estimated_rent_low, estimated_rent_mid, estimated_rent_high,
                        default_area_sqft, estimated_monthly_rent_inr, estimated_setup_capex_inr,
                        competitor_count, anchor_count, complementary_count,
                        population_density_per_sqkm, estimated_population,
                        cluster_state, agglomeration_bonus, reasons_json, risks_json,
                        computed_at
                    FROM h3_hex_scores
                    WHERE city_slug = %s
                      AND business_category = %s
                      AND service_mode = %s
                    ORDER BY viability_score DESC, hex_id ASC;
                    """,
                    (slug, business_category, service_mode),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        hex_id, city_slug, business_category, service_mode, resolution,
                        center_lat, center_lng, boundary_geojson, locality_label,
                        viability_score, grade, confidence, sub_scores_json,
                        estimated_rent_low, estimated_rent_mid, estimated_rent_high,
                        default_area_sqft, estimated_monthly_rent_inr, estimated_setup_capex_inr,
                        competitor_count, anchor_count, complementary_count,
                        population_density_per_sqkm, estimated_population,
                        cluster_state, agglomeration_bonus, reasons_json, risks_json,
                        computed_at
                    FROM h3_hex_scores
                    WHERE city_slug = %s
                      AND business_category = %s
                    ORDER BY viability_score DESC, hex_id ASC;
                    """,
                    (slug, business_category),
                )
            rows = cur.fetchall()
    return [_pg_row_to_hex_record(row) for row in rows]


def pg_get_hex_score_by_id(
    hex_id: str,
    business_category: str,
    service_mode: Optional[str] = None,
) -> Optional[HexScoreRecord]:
    """Fetch a single precomputed H3 hex score row from PostgreSQL."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if service_mode is not None:
                cur.execute(
                    """
                    SELECT
                        hex_id, city_slug, business_category, service_mode, resolution,
                        center_lat, center_lng, boundary_geojson, locality_label,
                        viability_score, grade, confidence, sub_scores_json,
                        estimated_rent_low, estimated_rent_mid, estimated_rent_high,
                        default_area_sqft, estimated_monthly_rent_inr, estimated_setup_capex_inr,
                        competitor_count, anchor_count, complementary_count,
                        population_density_per_sqkm, estimated_population,
                        cluster_state, agglomeration_bonus, reasons_json, risks_json,
                        computed_at
                    FROM h3_hex_scores
                    WHERE hex_id = %s
                      AND business_category = %s
                      AND service_mode = %s
                    LIMIT 1;
                    """,
                    (hex_id, business_category, service_mode),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        hex_id, city_slug, business_category, service_mode, resolution,
                        center_lat, center_lng, boundary_geojson, locality_label,
                        viability_score, grade, confidence, sub_scores_json,
                        estimated_rent_low, estimated_rent_mid, estimated_rent_high,
                        default_area_sqft, estimated_monthly_rent_inr, estimated_setup_capex_inr,
                        competitor_count, anchor_count, complementary_count,
                        population_density_per_sqkm, estimated_population,
                        cluster_state, agglomeration_bonus, reasons_json, risks_json,
                        computed_at
                    FROM h3_hex_scores
                    WHERE hex_id = %s
                      AND business_category = %s
                    ORDER BY viability_score DESC, service_mode ASC
                    LIMIT 1;
                    """,
                    (hex_id, business_category),
                )
            row = cur.fetchone()
    return _pg_row_to_hex_record(row) if row is not None else None


def pg_get_h3_coverage_stats() -> Dict[str, Dict[str, int]]:
    """Return {city_slug: {hex_count, total_rows}} across PostgreSQL h3_hex_scores."""
    pool = get_postgis_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    city_slug,
                    COUNT(DISTINCT hex_id) AS hex_count,
                    COUNT(*) AS total_rows
                FROM h3_hex_scores
                GROUP BY city_slug
                ORDER BY city_slug ASC;
                """
            )
            rows = cur.fetchall()
    return {
        str(row["city_slug"]): {
            "hex_count": int(row["hex_count"]),
            "total_rows": int(row["total_rows"]),
        }
        for row in rows
    }
