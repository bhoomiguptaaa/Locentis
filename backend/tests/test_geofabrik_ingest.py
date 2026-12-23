from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import main as app_main  # noqa: E402
from app.db import postgis_store  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import spatial as spatial_router  # noqa: E402
from app.services import worldpop_service  # noqa: E402
from app.services.pilot_cities import (  # noqa: E402
    PILOT_CITIES,
    get_pilot_city_for_coords,
    is_point_in_bbox,
)
from scripts.ingest_geofabrik import (  # noqa: E402
    DEFAULT_SNAPSHOT_DIR,
    extract_poi_record,
    ingest_batches,
    load_snapshot_records,
)


def test_pilot_city_bbox_matching():
    lucknow = get_pilot_city_for_coords(26.8467, 80.9462)
    assert lucknow is not None
    assert lucknow["slug"] == "lucknow"
    assert lucknow["state"] == "Uttar Pradesh"

    jaipur = get_pilot_city_for_coords(26.9124, 75.7873)
    assert jaipur is not None
    assert jaipur["slug"] == "jaipur"
    assert jaipur["state"] == "Rajasthan"

    bengaluru = get_pilot_city_for_coords(12.9716, 77.5946)
    assert bengaluru is None

    assert is_point_in_bbox(26.70, 80.78, PILOT_CITIES["lucknow"]["bbox"]) is True
    assert is_point_in_bbox(26.69, 80.78, PILOT_CITIES["lucknow"]["bbox"]) is False


def test_extract_poi_record_filters_bbox_and_irrelevant_tags():
    lucknow_bbox = PILOT_CITIES["lucknow"]["bbox"]

    # Out of bbox -> skipped
    outside = extract_poi_record(
        osm_id="node/1",
        lat=12.9716,
        lng=77.5946,
        tags={"amenity": "cafe", "name": "Bengaluru Cafe"},
        city_slug="lucknow",
        city_bbox=lucknow_bbox,
    )
    assert outside is None

    # Irrelevant OSM tags inside bbox -> skipped
    street_lamp = extract_poi_record(
        osm_id="node/2",
        lat=26.8467,
        lng=80.9462,
        tags={"highway": "street_lamp"},
        city_slug="lucknow",
        city_bbox=lucknow_bbox,
    )
    assert street_lamp is None

    waste_basket = extract_poi_record(
        osm_id="node/3",
        lat=26.8467,
        lng=80.9462,
        tags={"amenity": "waste_basket"},
        city_slug="lucknow",
        city_bbox=lucknow_bbox,
    )
    assert waste_basket is None

    # Valid commercial POI without explicit name -> deterministically normalized
    valid = extract_poi_record(
        osm_id="node/4",
        lat=26.8467,
        lng=80.9462,
        tags={"amenity": "cafe"},
        city_slug="Lucknow",
        city_bbox=lucknow_bbox,
    )
    assert valid is not None
    assert valid["osm_id"] == "node/4"
    assert valid["osm_type"] == "amenity:cafe"
    assert valid["amenity"] == "cafe"
    assert valid["name"] == "Unnamed Cafe"
    assert valid["city_slug"] == "lucknow"
    assert valid["snapshot_source"] == "geofabrik-india"


def test_pilot_snapshot_files_load_and_batch_ingest():
    lucknow_records = load_snapshot_records(
        snapshot_path=DEFAULT_SNAPSHOT_DIR / "lucknow.json",
        city_slug="lucknow",
        city_bbox=PILOT_CITIES["lucknow"]["bbox"],
    )
    jaipur_records = load_snapshot_records(
        snapshot_path=DEFAULT_SNAPSHOT_DIR / "jaipur.json",
        city_slug="jaipur",
        city_bbox=PILOT_CITIES["jaipur"]["bbox"],
    )

    assert len(lucknow_records) >= 35
    assert len(jaipur_records) >= 35
    assert all(r["city_slug"] == "lucknow" for r in lucknow_records)
    assert all(r["city_slug"] == "jaipur" for r in jaipur_records)

    batches_seen: List[int] = []

    def fake_upsert(batch: List[Dict[str, Any]]) -> int:
        batches_seen.append(len(batch))
        return len(batch)

    total = ingest_batches(lucknow_records, batch_size=15, upsert_fn=fake_upsert)
    assert total == len(lucknow_records)
    assert len(batches_seen) >= 3


def test_postgis_first_analyze_never_calls_overpass_and_is_deterministic(
    monkeypatch: pytest.MonkeyPatch,
):
    class _StubPool:
        def close(self) -> None:
            return None

    sample_pg_pois = {
        "competitors": [
            {
                "id": "snapshot/lucknow/node/104",
                "name": "Cherry Tree Cafe Hazratganj",
                "bucket": "competitors",
                "osm_type": "amenity:cafe",
                "lat": 26.8479,
                "lng": 80.9478,
                "distance_m": 207.2,
            },
            {
                "id": "snapshot/lucknow/node/106",
                "name": "Royal Cafe Hazratganj",
                "bucket": "competitors",
                "osm_type": "amenity:restaurant",
                "lat": 26.8484,
                "lng": 80.9458,
                "distance_m": 193.2,
            },
        ],
        "demand_anchors": [
            {
                "id": "snapshot/lucknow/node/101",
                "name": "Hazratganj Metro Station",
                "bucket": "demand_anchors",
                "osm_type": "railway:station",
                "lat": 26.8495,
                "lng": 80.9465,
                "distance_m": 312.8,
            },
            {
                "id": "snapshot/lucknow/node/103",
                "name": "Sahara Ganj Mall",
                "bucket": "demand_anchors",
                "osm_type": "shop:mall",
                "lat": 26.8518,
                "lng": 80.945,
                "distance_m": 579.5,
            },
        ],
        "complementary": [
            {
                "id": "snapshot/lucknow/node/108",
                "name": "Universal Booksellers",
                "bucket": "complementary",
                "osm_type": "shop:books",
                "lat": 26.8469,
                "lng": 80.9469,
                "distance_m": 72.9,
            }
        ],
    }

    overpass_calls = {"count": 0}

    async def fail_if_overpass_called(*_args, **_kwargs):
        overpass_calls["count"] += 1
        raise AssertionError("Overpass must not be called for PostGIS-ingested pilot cities")

    monkeypatch.setenv("DATABASE_URL", "postgresql://locentis:locentis@db:5432/locentis")
    monkeypatch.setattr(postgis_store, "init_postgis_pool", lambda *a, **kw: _StubPool())
    monkeypatch.setattr(app_main, "init_postgis_pool", lambda *a, **kw: _StubPool())
    monkeypatch.setattr(spatial_router, "is_postgis_enabled", lambda: True)
    monkeypatch.setattr(spatial_router, "query_postgis_pois", lambda **_kw: sample_pg_pois)
    monkeypatch.setattr(
        worldpop_service,
        "query_worldpop_in_radius",
        lambda **_kw: {
            "total_population": 54000.0,
            "sampled_area_sqkm": 3.0,
            "cells_sampled": 3,
        },
    )
    monkeypatch.setattr(spatial_router, "fetch_spatial_pois", fail_if_overpass_called)

    payload = {
        "lat": 26.8467,
        "lng": 80.9462,
        "radius_m": 1000,
        "business_category": "cafe_fnb",
        "city_name": "Lucknow",
    }

    with TestClient(app) as client:
        first = client.post("/api/v1/spatial/analyze", json=payload)
        second = client.post("/api/v1/spatial/analyze", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    body_one = first.json()
    body_two = second.json()

    assert overpass_calls["count"] == 0
    assert body_one["data_source"] == "postgis-geofabrik"
    assert body_one["cache_hit"] is True
    assert body_one["counts"] == {
        "competitors": 2,
        "demand_anchors": 2,
        "complementary": 1,
        "total": 5,
    }
    assert body_one["scoring"]["viability_score"] == body_two["scoring"]["viability_score"]
    assert body_one["pois"] == body_two["pois"]


def test_postgis_pilot_city_empty_radius_skips_overpass_when_ingested(
    monkeypatch: pytest.MonkeyPatch,
):
    class _StubPool:
        def close(self) -> None:
            return None

    overpass_calls = {"count": 0}

    async def fail_if_overpass_called(*_args, **_kwargs):
        overpass_calls["count"] += 1
        return {"counts": {}, "pois": {}}

    monkeypatch.setenv("DATABASE_URL", "postgresql://locentis:locentis@db:5432/locentis")
    monkeypatch.setattr(app_main, "init_postgis_pool", lambda *a, **kw: _StubPool())
    monkeypatch.setattr(spatial_router, "is_postgis_enabled", lambda: True)
    monkeypatch.setattr(spatial_router, "query_postgis_pois", lambda **_kw: None)
    monkeypatch.setattr(spatial_router, "has_ingested_city", lambda slug: slug == "jaipur")
    monkeypatch.setattr(spatial_router, "fetch_spatial_pois", fail_if_overpass_called)

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/spatial/scan",
            json={
                "lat": 26.9124,
                "lng": 75.7873,
                "radius_m": 500,
                "business_category": "retail",
                "city_name": "Jaipur",
            },
        )

    assert resp.status_code == 200
    body = resp.json()
    assert overpass_calls["count"] == 0
    assert body["data_source"] == "postgis-geofabrik"
    assert body["cache_hit"] is True
    assert body["counts"]["total"] == 0


def test_spatial_coverage_endpoint_sqlite_and_postgis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "cov_sqlite.db"))

    with TestClient(app) as client:
        sqlite_cov = client.get("/api/v1/spatial/coverage")

    assert sqlite_cov.status_code == 200
    sqlite_data = sqlite_cov.json()
    assert sqlite_data["storage_backend"] == "sqlite"
    assert sqlite_data["postgis_enabled"] is False
    assert {c["slug"] for c in sqlite_data["pilot_cities"]} == {"lucknow", "jaipur"}
    assert all(c["ready"] is False and c["ingested_poi_count"] == 0 for c in sqlite_data["pilot_cities"])

    class _StubPool:
        def close(self) -> None:
            return None

    monkeypatch.setenv("DATABASE_URL", "postgresql://locentis:locentis@db:5432/locentis")
    monkeypatch.setattr(app_main, "init_postgis_pool", lambda *a, **kw: _StubPool())
    monkeypatch.setattr(spatial_router, "is_postgis_enabled", lambda: True)
    monkeypatch.setattr(
        spatial_router,
        "get_ingested_city_stats",
        lambda: {"lucknow": 40, "jaipur": 40},
    )
    monkeypatch.setattr(
        spatial_router,
        "get_worldpop_city_stats",
        lambda: {"lucknow": 48, "jaipur": 48},
    )

    with TestClient(app) as client:
        pg_cov = client.get("/api/v1/spatial/coverage")

    assert pg_cov.status_code == 200
    pg_data = pg_cov.json()
    assert pg_data["storage_backend"] == "postgis"
    assert pg_data["postgis_enabled"] is True
    assert all(
        c["ready"] is True and c["ingested_poi_count"] == 40 and c["worldpop_cells"] == 48
        for c in pg_data["pilot_cities"]
    )
