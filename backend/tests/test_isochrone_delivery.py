from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict

import httpx
import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db import postgis_store  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import spatial as spatial_router  # noqa: E402
from app.services import isochrone_service, overpass_service  # noqa: E402
from app.services.pilot_cities import PILOT_CITIES  # noqa: E402
from scripts.ingest_geofabrik import (  # noqa: E402
    DEFAULT_SNAPSHOT_DIR,
    ingest_snapshot_file,
)


@pytest.fixture(autouse=True)
def clean_isochrone_cache(monkeypatch: pytest.MonkeyPatch):
    isochrone_service.reset_isochrone_cache()
    monkeypatch.delenv("ORS_API_KEY", raising=False)
    monkeypatch.delenv("ISOCHRONE_PROVIDER", raising=False)
    try:
        yield
    finally:
        isochrone_service.reset_isochrone_cache()


def test_geometry_helpers_area_and_point_in_polygon():
    # ~2km x 2km square around Bengaluru (12.9716, 77.5946)
    square_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [77.585, 12.962],
                [77.604, 12.962],
                [77.604, 12.980],
                [77.585, 12.980],
                [77.585, 12.962],
            ]
        ],
    }

    area = isochrone_service.compute_polygon_area_sqkm(square_poly)
    assert 3.5 <= area <= 4.6

    assert isochrone_service.point_in_geojson_polygon(77.5946, 12.9716, square_poly) is True
    assert isochrone_service.point_in_geojson_polygon(77.6200, 12.9716, square_poly) is False

    # Polygon with interior exclusion hole
    donut_poly = {
        "type": "Polygon",
        "coordinates": [
            square_poly["coordinates"][0],
            [
                [77.592, 12.969],
                [77.597, 12.969],
                [77.597, 12.974],
                [77.592, 12.974],
                [77.592, 12.969],
            ],
        ],
    }
    assert isochrone_service.point_in_geojson_polygon(77.5946, 12.9716, donut_poly) is False
    assert isochrone_service.point_in_geojson_polygon(77.5880, 12.9660, donut_poly) is True

    multi_poly = {
        "type": "MultiPolygon",
        "coordinates": [square_poly["coordinates"]],
    }
    assert isochrone_service.point_in_geojson_polygon(77.5946, 12.9716, multi_poly) is True


@pytest.mark.anyio
async def test_isochrone_providers_ors_valhalla_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
):
    sample_geom = {
        "type": "Polygon",
        "coordinates": [
            [
                [80.935, 26.835],
                [80.958, 26.835],
                [80.958, 26.858],
                [80.935, 26.858],
                [80.935, 26.835],
            ]
        ],
    }

    # 1. OpenRouteService when ORS_API_KEY is configured
    ors_calls = {"count": 0}

    def ors_transport(request: httpx.Request) -> httpx.Response:
        ors_calls["count"] += 1
        assert "openrouteservice.org" in str(request.url)
        assert request.headers["Authorization"] == "test-ors-key"
        return httpx.Response(
            200,
            json={"features": [{"type": "Feature", "geometry": sample_geom}]},
        )

    monkeypatch.setenv("ORS_API_KEY", "test-ors-key")
    async with httpx.AsyncClient(transport=httpx.MockTransport(ors_transport)) as client:
        ors_iso = await isochrone_service.get_delivery_isochrone(
            lat=26.8467,
            lng=80.9462,
            travel_time_min=15,
            client=client,
        )

    assert ors_calls["count"] == 1
    assert ors_iso["provider"] == "openrouteservice"
    assert ors_iso["travel_time_min"] == 15
    assert ors_iso["area_sqkm"] > 4.0
    assert ors_iso["polygon"] == sample_geom

    # 2. Valhalla motor_scooter when ORS_API_KEY is absent + in-memory cache hit
    isochrone_service.reset_isochrone_cache()
    monkeypatch.delenv("ORS_API_KEY", raising=False)
    valhalla_calls = {"count": 0}

    def valhalla_transport(request: httpx.Request) -> httpx.Response:
        valhalla_calls["count"] += 1
        assert "valhalla" in str(request.url)
        return httpx.Response(
            200,
            json={"features": [{"type": "Feature", "geometry": sample_geom}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(valhalla_transport)) as client:
        val_iso_1 = await isochrone_service.get_delivery_isochrone(
            lat=26.8467,
            lng=80.9462,
            travel_time_min=15,
            costing="motor_scooter",
            client=client,
        )
        val_iso_2 = await isochrone_service.get_delivery_isochrone(
            lat=26.84671,
            lng=80.94621,
            travel_time_min=15,
            costing="motor_scooter",
            client=client,
        )

    assert valhalla_calls["count"] == 1
    assert val_iso_1["provider"] == "valhalla"
    assert val_iso_2 == val_iso_1

    # 3. Deterministic road-calibrated fallback on routing failure
    isochrone_service.reset_isochrone_cache()

    def failing_transport(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Routing timeout")

    async with httpx.AsyncClient(transport=httpx.MockTransport(failing_transport)) as client:
        fallback_iso = await isochrone_service.get_delivery_isochrone(
            lat=26.8467,
            lng=80.9462,
            travel_time_min=15,
            client=client,
        )

    assert fallback_iso["provider"] == "estimated-road-isochrone"
    assert fallback_iso["polygon"]["type"] == "Polygon"
    assert len(fallback_iso["polygon"]["coordinates"][0]) == 33
    assert fallback_iso["area_sqkm"] > 8.0


def test_delivery_analyze_filters_pois_and_isolates_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "delivery_cache.db"))

    # Polygon covers Hazratganj center (26.8467, 80.9462) +/- 0.008 deg
    tight_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [80.938, 26.839],
                [80.954, 26.839],
                [80.954, 26.854],
                [80.938, 26.854],
                [80.938, 26.839],
            ]
        ],
    }

    async def fake_isochrone(lat: float, lng: float, travel_time_min: int = 15, **_kw):
        _ = (lat, lng)
        return {
            "provider": "valhalla",
            "travel_time_min": travel_time_min,
            "area_sqkm": 2.75,
            "effective_radius_m": 935,
            "max_radius_m": 1500,
            "polygon": tight_poly,
        }

    overpass_elements = [
        {
            "type": "node",
            "id": 1,
            "lat": 26.8479,
            "lon": 80.9478,
            "tags": {"name": "Inside Hazratganj Cafe", "amenity": "cafe"},
        },
        {
            "type": "node",
            "id": 2,
            "lat": 26.8490,
            "lon": 80.9465,
            "tags": {"name": "Inside Apartments", "building": "apartments"},
        },
        {
            "type": "node",
            "id": 3,
            "lat": 26.8595,
            "lon": 80.9465,
            "tags": {"name": "Outside Polygon Diner", "amenity": "restaurant"},
        },
    ]

    overpass_calls = {"count": 0}

    def fake_overpass(_request: httpx.Request) -> httpx.Response:
        overpass_calls["count"] += 1
        return httpx.Response(200, json={"elements": overpass_elements})

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(spatial_router, "get_delivery_isochrone", fake_isochrone)
    monkeypatch.setattr(
        overpass_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(fake_overpass), **kw),
    )

    with TestClient(app) as client:
        delivery_resp = client.post(
            "/api/v1/spatial/analyze",
            json={
                "lat": 26.8467,
                "lng": 80.9462,
                "radius_m": 1000,
                "business_category": "cloud_kitchen",
                "city_name": "Lucknow",
                "service_mode": "delivery",
                "travel_time_min": 15,
            },
        )
        assert delivery_resp.status_code == 200
        d_body = delivery_resp.json()

        assert overpass_calls["count"] == 1
        assert d_body["catchment"]["mode"] == "delivery"
        assert d_body["catchment"]["provider"] == "valhalla"
        assert d_body["catchment"]["travel_time_min"] == 15
        assert d_body["catchment"]["polygon"] == tight_poly
        # Outside restaurant (lat 26.8595) must be excluded by polygon filter
        comp_names = [p["name"] for p in d_body["pois"]["competitors"]]
        assert comp_names == ["Inside Hazratganj Cafe"]
        assert d_body["counts"]["total"] == 2

        # Walk-in scan at exact same coordinates must NOT collide with delivery cache
        walkin_resp = client.post(
            "/api/v1/spatial/analyze",
            json={
                "lat": 26.8467,
                "lng": 80.9462,
                "radius_m": 1500,
                "business_category": "cloud_kitchen",
                "city_name": "Lucknow",
                "service_mode": "walk_in",
            },
        )
        assert walkin_resp.status_code == 200
        w_body = walkin_resp.json()
        assert overpass_calls["count"] == 2
        assert w_body["cache_hit"] is False
        assert w_body["catchment"]["mode"] == "walk_in"
        assert w_body["catchment"]["polygon"] is None
        assert w_body["counts"]["total"] == 3


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires live PostGIS")
def test_live_postgis_st_covers_polygon_query(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", dsn)
    postgis_store.close_postgis_pool()

    # Tight Hazratganj polygon excluding Gomti Nagar extension Phoenix Palassio (26.8095, 81.011)
    hazratganj_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [80.935, 26.840],
                [80.955, 26.840],
                [80.955, 26.855],
                [80.935, 26.855],
                [80.935, 26.840],
            ]
        ],
    }

    try:
        postgis_store.init_postgis_pool(dsn=dsn, initialize_schema=True)
        ingest_snapshot_file(
            snapshot_path=DEFAULT_SNAPSHOT_DIR / "lucknow.json",
            city_slug="lucknow",
            city_bbox=PILOT_CITIES["lucknow"]["bbox"],
        )

        pois = postgis_store.query_postgis_pois_in_polygon(
            lat=26.8467,
            lng=80.9462,
            polygon_geojson=hazratganj_poly,
            business_category="cafe_fnb",
        )
        assert pois is not None
        anchor_names = {p["name"] for p in pois["demand_anchors"]}
        assert "Hazratganj Metro Station" in anchor_names
        assert "Phoenix Palassio Mall" not in anchor_names
    finally:
        postgis_store.close_postgis_pool()
