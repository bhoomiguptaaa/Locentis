from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import main as app_main  # noqa: E402
from app.db import postgis_store  # noqa: E402
from app.main import app  # noqa: E402
from app.services.overpass_service import (  # noqa: E402
    classify_element,
    classify_osm_tags,
)
from app.services.scoring_service import score_site  # noqa: E402


class _FakeCursor:
    def __init__(self, rows: Optional[List[Dict[str, Any]]] = None):
        self.rows = rows or []
        self.executed: List[Tuple[str, Any]] = []
        self.many_executed: List[Tuple[str, List[Any]]] = []
        self.rowcount = 1

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def executemany(self, sql: str, params_seq: List[Any]) -> None:
        self.many_executed.append((sql, list(params_seq)))

    def fetchall(self) -> List[Dict[str, Any]]:
        return list(self.rows)

    def fetchone(self) -> Optional[Dict[str, Any]]:
        return self.rows[0] if self.rows else None


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor):
        self.cursor_obj = cursor
        self.committed = False

    def __enter__(self) -> "_FakeConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def cursor(self) -> _FakeCursor:
        return self.cursor_obj

    def commit(self) -> None:
        self.committed = True


class _FakePool:
    def __init__(self, cursor: _FakeCursor):
        self.cursor_obj = cursor
        self.conn_obj = _FakeConnection(cursor)
        self.closed = False

    def connection(self) -> _FakeConnection:
        return self.conn_obj

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    ("category", "tags", "expected"),
    [
        ("cafe_fnb", {"amenity": "cafe"}, ("competitors", "amenity:cafe")),
        ("cafe_fnb", {"railway": "subway_entrance"}, ("demand_anchors", "railway:subway_entrance")),
        ("cafe_fnb", {"shop": "books"}, ("complementary", "shop:books")),
        ("retail", {"shop": "clothes"}, ("competitors", "shop:clothes")),
        ("retail", {"shop": "mall"}, ("demand_anchors", "shop:mall")),
        ("retail", {"amenity": "cafe"}, ("complementary", "amenity:cafe")),
        ("tech_coworking", {"office": "coworking"}, ("competitors", "office:coworking")),
        ("tech_coworking", {"office": "it"}, ("demand_anchors", "office:it")),
        ("tech_coworking", {"amenity": "cafe"}, ("complementary", "amenity:cafe")),
        ("health_wellness", {"leisure": "fitness_centre"}, ("competitors", "leisure:fitness_centre")),
        ("health_wellness", {"amenity": "hospital"}, ("demand_anchors", "amenity:hospital")),
        ("health_wellness", {"leisure": "park"}, ("complementary", "leisure:park")),
        ("quick_commerce", {"shop": "supermarket"}, ("competitors", "shop:supermarket")),
        ("quick_commerce", {"amenity": "marketplace"}, ("competitors", "amenity:marketplace")),
        ("quick_commerce", {"amenity": "pharmacy"}, ("complementary", "amenity:pharmacy")),
    ],
)
def test_classify_osm_tags_parity_across_all_categories(
    category: str,
    tags: Dict[str, Any],
    expected: Tuple[str, str],
):
    assert classify_osm_tags(tags, category) == expected
    assert classify_element(tags, category) == expected


def test_is_postgis_enabled_detection(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert postgis_store.is_postgis_enabled() is False

    monkeypatch.setenv("DATABASE_URL", "   ")
    assert postgis_store.is_postgis_enabled() is False

    monkeypatch.setenv("DATABASE_URL", "sqlite:///tmp/test.db")
    assert postgis_store.is_postgis_enabled() is False

    monkeypatch.setenv("DATABASE_URL", "postgresql://locentis:locentis@localhost:5432/locentis")
    assert postgis_store.is_postgis_enabled() is True

    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@db:5432/locentis")
    assert postgis_store.is_postgis_enabled() is True


def test_health_endpoint_reports_sqlite_and_postgis_modes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "health_sqlite.db"))

    with TestClient(app) as client:
        sqlite_resp = client.get("/api/health")
    assert sqlite_resp.status_code == 200
    assert sqlite_resp.json() == {
        "status": "ok",
        "service": "locentis-api",
        "region": "IN",
        "version": "1.0.0",
        "storage_backend": "sqlite",
        "postgis_enabled": False,
        "ingested_cities": {},
    }

    fake_pool = _FakePool(
        _FakeCursor(
            rows=[
                {"city_slug": "jaipur", "poi_count": 40},
                {"city_slug": "lucknow", "poi_count": 40},
            ]
        )
    )
    monkeypatch.setenv("DATABASE_URL", "postgresql://locentis:locentis@db:5432/locentis")
    monkeypatch.setattr(postgis_store, "init_postgis_pool", lambda *a, **kw: fake_pool)
    monkeypatch.setattr(app_main, "init_postgis_pool", lambda *a, **kw: fake_pool)
    monkeypatch.setattr(postgis_store, "get_postgis_pool", lambda: fake_pool)

    with TestClient(app) as client:
        pg_resp = client.get("/api/health")
    assert pg_resp.status_code == 200
    assert pg_resp.json() == {
        "status": "ok",
        "service": "locentis-api",
        "region": "IN",
        "version": "1.0.0",
        "storage_backend": "postgis",
        "postgis_enabled": True,
        "ingested_cities": {"jaipur": 40, "lucknow": 40},
    }


def test_init_postgis_schema_emits_gist_and_core_tables():
    cursor = _FakeCursor()
    fake_pool = _FakePool(cursor)

    postgis_store.init_postgis_schema(pool=fake_pool)

    joined_sql = "\n".join(sql for sql, _ in cursor.executed)
    assert "CREATE EXTENSION IF NOT EXISTS postgis;" in joined_sql
    assert "CREATE TABLE IF NOT EXISTS osm_pois" in joined_sql
    assert "USING GIST (geom)" in joined_sql
    assert "idx_osm_pois_city_slug" in joined_sql
    assert "CREATE TABLE IF NOT EXISTS spatial_cache" in joined_sql
    assert "CREATE TABLE IF NOT EXISTS saved_sites" in joined_sql
    assert fake_pool.conn_obj.committed is True


def test_query_postgis_pois_sql_ordering_and_bucketing(monkeypatch: pytest.MonkeyPatch):
    rows = [
        {
            "osm_id": "node/200",
            "name": "Third Wave Coffee",
            "osm_type": "amenity:cafe",
            "amenity": "cafe",
            "shop": None,
            "office": None,
            "railway": None,
            "public_transport": None,
            "highway": None,
            "leisure": None,
            "landuse": None,
            "tags_json": {"amenity": "cafe", "name": "Third Wave Coffee"},
            "lat": 12.9718,
            "lng": 77.6412,
            "distance_m": 180.04,
        },
        {
            "osm_id": "node/100",
            "name": "   ",
            "osm_type": "amenity:cafe",
            "amenity": "cafe",
            "shop": None,
            "office": None,
            "railway": None,
            "public_transport": None,
            "highway": None,
            "leisure": None,
            "landuse": None,
            "tags_json": {"amenity": "cafe"},
            "lat": 12.9717,
            "lng": 77.6411,
            "distance_m": 180.02,
        },
        {
            "osm_id": "node/300",
            "name": "Indiranagar Metro",
            "osm_type": "railway:station",
            "amenity": None,
            "shop": None,
            "office": None,
            "railway": "station",
            "public_transport": None,
            "highway": None,
            "leisure": None,
            "landuse": None,
            "tags_json": {"railway": "station"},
            "lat": 12.9784,
            "lng": 77.6408,
            "distance_m": 420.26,
        },
        {
            "osm_id": "node/400",
            "name": "Blossom Books",
            "osm_type": "shop:books",
            "amenity": None,
            "shop": "books",
            "office": None,
            "railway": None,
            "public_transport": None,
            "highway": None,
            "leisure": None,
            "landuse": None,
            "tags_json": {},
            "lat": 12.9750,
            "lng": 77.6400,
            "distance_m": 310.5,
        },
    ]

    cursor = _FakeCursor(rows=rows)
    fake_pool = _FakePool(cursor)
    monkeypatch.setattr(postgis_store, "get_postgis_pool", lambda: fake_pool)

    result = postgis_store.query_postgis_pois(
        lat=12.9716,
        lng=77.6410,
        radius_m=1000,
        business_category="cafe_fnb",
    )

    assert result is not None
    assert len(cursor.executed) == 1
    sql, params = cursor.executed[0]
    assert "ST_DWithin(" in sql
    assert "ST_Distance(" in sql
    assert "ST_MakePoint(%s, %s)" in sql
    assert "ORDER BY distance_m ASC, osm_id ASC" in sql
    # Verify longitude is passed before latitude to ST_MakePoint
    assert params == (77.6410, 12.9716, 77.6410, 12.9716, 1000.0)

    assert [p["id"] for p in result["competitors"]] == ["node/100", "node/200"]
    assert result["competitors"][0]["name"] == "Unnamed Cafe"
    assert result["competitors"][0]["distance_m"] == 180.0
    assert result["demand_anchors"][0]["id"] == "node/300"
    assert result["demand_anchors"][0]["distance_m"] == 420.3
    assert result["complementary"][0]["id"] == "node/400"


def test_query_postgis_pois_returns_none_when_empty(monkeypatch: pytest.MonkeyPatch):
    cursor = _FakeCursor(rows=[])
    fake_pool = _FakePool(cursor)
    monkeypatch.setattr(postgis_store, "get_postgis_pool", lambda: fake_pool)

    result = postgis_store.query_postgis_pois(
        lat=12.9716,
        lng=77.6410,
        radius_m=1000,
        business_category="retail",
    )
    assert result is None


def test_upsert_osm_pois_and_city_stats(monkeypatch: pytest.MonkeyPatch):
    cursor = _FakeCursor(
        rows=[
            {"city_slug": "bengaluru", "poi_count": 42},
            {"city_slug": "pune", "poi_count": 19},
        ]
    )
    fake_pool = _FakePool(cursor)
    monkeypatch.setattr(postgis_store, "get_postgis_pool", lambda: fake_pool)

    upserted = postgis_store.upsert_osm_pois(
        [
            {
                "osm_id": "node/1",
                "name": "Blue Tokai",
                "osm_type": "amenity:cafe",
                "amenity": "cafe",
                "tags_json": {"amenity": "cafe"},
                "city_slug": "Bengaluru",
                "lat": 12.9716,
                "lng": 77.6410,
            }
        ]
    )
    assert upserted == 1
    assert len(cursor.many_executed) == 1
    upsert_sql, batch = cursor.many_executed[0]
    assert "ON CONFLICT (osm_id) DO UPDATE" in upsert_sql
    assert "ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography" in upsert_sql
    # Check normalized city_slug and lng/lat ST_MakePoint parameters
    assert batch[0][12] == "bengaluru"
    assert batch[0][13] == 12.9716
    assert batch[0][14] == 77.6410
    assert batch[0][15] == 77.6410
    assert batch[0][16] == 12.9716

    stats = postgis_store.get_ingested_city_stats()
    assert stats == {"bengaluru": 42, "pune": 19}


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires live PostGIS")
def test_live_postgis_roundtrip(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", dsn)
    postgis_store.close_postgis_pool()

    test_ids = [
        "test/node/cafe-near",
        "test/node/metro-mid",
        "test/node/cafe-outside",
    ]
    saved_id: Optional[str] = None
    cache_key = "12.972:77.641:1000:cafe_fnb:test"

    try:
        postgis_store.init_postgis_pool(dsn=dsn, initialize_schema=True)

        count = postgis_store.upsert_osm_pois(
            [
                {
                    "osm_id": test_ids[0],
                    "name": "Test Near Cafe",
                    "osm_type": "amenity:cafe",
                    "amenity": "cafe",
                    "city_slug": "test-bengaluru",
                    "lat": 12.9722,
                    "lng": 77.6415,
                    "tags_json": {"amenity": "cafe"},
                },
                {
                    "osm_id": test_ids[1],
                    "name": "Test Metro",
                    "osm_type": "railway:station",
                    "railway": "station",
                    "city_slug": "test-bengaluru",
                    "lat": 12.9752,
                    "lng": 77.6412,
                    "tags_json": {"railway": "station"},
                },
                {
                    "osm_id": test_ids[2],
                    "name": "Test Far Cafe",
                    "osm_type": "amenity:cafe",
                    "amenity": "cafe",
                    "city_slug": "test-bengaluru",
                    "lat": 12.9960,
                    "lng": 77.6410,
                    "tags_json": {"amenity": "cafe"},
                },
            ]
        )
        assert count == 3

        pois = postgis_store.query_postgis_pois(
            lat=12.9716,
            lng=77.6410,
            radius_m=1000,
            business_category="cafe_fnb",
        )
        assert pois is not None
        comp_ids = {p["id"] for p in pois["competitors"]}
        anchor_ids = {p["id"] for p in pois["demand_anchors"]}
        assert test_ids[0] in comp_ids
        assert test_ids[1] in anchor_ids
        assert test_ids[2] not in comp_ids

        stats = postgis_store.get_ingested_city_stats()
        assert stats.get("test-bengaluru", 0) >= 3

        payload = {"counts": {"competitors": 1, "demand_anchors": 1, "complementary": 0, "total": 2}, "pois": pois}
        postgis_store.save_pg_cached_scan(
            cache_key=cache_key,
            lat=12.9716,
            lng=77.6410,
            radius_m=1000,
            business_category="cafe_fnb",
            payload=payload,
            ttl_seconds=300,
        )
        cached = postgis_store.get_pg_cached_scan(cache_key)
        assert cached is not None
        assert cached["counts"]["total"] == 2

        from app.models.schemas import SiteAnalyzeResponse, UnitEconomicsRequest
        from app.services.economics_service import simulate_unit_economics

        scoring = score_site(
            lat=12.9716,
            lng=77.6410,
            radius_m=1000,
            business_category="cafe_fnb",
            pois=pois,
            city_name="Bengaluru",
        )
        analysis = SiteAnalyzeResponse(
            location={"lat": 12.9716, "lng": 77.6410, "city_name": "Bengaluru"},
            radius_m=1000,
            business_category="cafe_fnb",
            cache_hit=False,
            data_source="postgis-osm",
            counts=payload["counts"],
            pois=pois,
            scoring=scoring,
        )
        econ = simulate_unit_economics(
            UnitEconomicsRequest(
                business_category="cafe_fnb",
                rent_per_sqft_inr=float(scoring.estimated_rent_inr_sqft.mid),
                viability_score=scoring.viability_score,
                demand_pull=scoring.factor_breakdown.sub_scores.demand_pull,
                competitive_headroom=scoring.factor_breakdown.sub_scores.competitive_headroom,
            )
        )
        saved = postgis_store.pg_save_site(
            label="PostGIS Live Integration Test",
            site_analysis=analysis,
            unit_economics=econ,
        )
        saved_id = saved.id
        listed_ids = {item.id for item in postgis_store.pg_list_saved_sites()}
        assert saved_id in listed_ids
        fetched = postgis_store.pg_get_saved_sites_by_ids([saved_id])
        assert len(fetched) == 1 and fetched[0].id == saved_id
        assert postgis_store.pg_delete_saved_site(saved_id) is True
        saved_id = None
    finally:
        try:
            pool = postgis_store.get_postgis_pool()
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM osm_pois WHERE osm_id = ANY(%s);", (test_ids,))
                    cur.execute("DELETE FROM spatial_cache WHERE cache_key = %s;", (cache_key,))
                    if saved_id:
                        cur.execute("DELETE FROM saved_sites WHERE id = %s;", (saved_id,))
                conn.commit()
        finally:
            postgis_store.close_postgis_pool()
