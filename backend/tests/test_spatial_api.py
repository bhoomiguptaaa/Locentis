from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

# Allow running pytest cleanly from either repo root or backend/.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.services import overpass_service  # noqa: E402


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide a FastAPI TestClient wired to an isolated temporary SQLite database."""
    test_db = tmp_path / "test_locentis.db"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(test_db))
    with TestClient(app) as client:
        yield client


def test_health_endpoint_returns_ok(isolated_client: TestClient):
    response = isolated_client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "locentis-api",
        "region": "IN",
        "version": "1.0.0",
        "storage_backend": "sqlite",
        "postgis_enabled": False,
        "ingested_cities": {},
    }


@pytest.mark.parametrize(
    ("city", "lat", "lng"),
    [
        ("London", 51.5072, -0.1276),
        ("Austin", 30.2672, -97.7431),
        ("Tokyo", 35.6762, 139.6503),
    ],
)
def test_india_geofence_rejects_outside_india_with_422(
    isolated_client: TestClient,
    city: str,
    lat: float,
    lng: float,
):
    response = isolated_client.post(
        "/api/v1/spatial/scan",
        json={
            "lat": lat,
            "lng": lng,
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": city,
        },
    )
    assert response.status_code == 422
    assert "outside India" in response.text


def test_radius_bounds_rejected_with_422(isolated_client: TestClient):
    too_small = isolated_client.post(
        "/api/v1/spatial/scan",
        json={"lat": 12.9716, "lng": 77.5946, "radius_m": 250, "business_category": "retail"},
    )
    too_large = isolated_client.post(
        "/api/v1/spatial/scan",
        json={"lat": 12.9716, "lng": 77.5946, "radius_m": 5000, "business_category": "retail"},
    )
    assert too_small.status_code == 422
    assert too_large.status_code == 422


def test_haversine_distance_accuracy():
    assert overpass_service.haversine_distance_m(12.9716, 77.5946, 12.9716, 77.5946) == 0.0

    # Bengaluru MG Road (12.9756, 77.6057) -> Indiranagar 100 Ft Rd (12.9784, 77.6412)
    dist = overpass_service.haversine_distance_m(12.9756, 77.6057, 12.9784, 77.6412)
    assert 3800.0 <= dist <= 3950.0


def test_india_cities_poi_bucketing_and_cache_hit(
    isolated_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    sample_overpass_elements = [
        {
            "type": "node",
            "id": 101,
            "lat": 12.9788,
            "lon": 77.6415,
            "tags": {"name": "Third Wave Coffee", "amenity": "cafe"},
        },
        {
            "type": "way",
            "id": 102,
            "center": {"lat": 12.9765, "lon": 77.6400},
            "tags": {"name": "Glen's Bakehouse", "amenity": "bakery"},
        },
        {
            "type": "node",
            "id": 201,
            "lat": 12.9783,
            "lon": 77.6386,
            "tags": {"name": "Indiranagar Metro Station", "railway": "station"},
        },
        {
            "type": "way",
            "id": 301,
            "center": {"lat": 12.9795, "lon": 77.6432},
            "tags": {"name": "Blossoms Book House", "shop": "books"},
        },
        {
            "type": "node",
            "id": 999,
            "lat": 12.9785,
            "lon": 77.6413,
            "tags": {"highway": "street_lamp"},
        },
    ]

    call_counter = {"count": 0}

    def fake_transport(request: httpx.Request) -> httpx.Response:
        call_counter["count"] += 1
        assert "overpass" in str(request.url)
        return httpx.Response(200, json={"elements": sample_overpass_elements})

    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(overpass_service.httpx, "AsyncClient", mock_client_factory)

    # First Bengaluru call -> hits mocked Overpass (cache_hit=False)
    first = isolated_client.post(
        "/api/v1/spatial/scan",
        json={
            "lat": 12.9784,
            "lng": 77.6412,
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": "Bengaluru",
        },
    )
    assert first.status_code == 200
    body = first.json()
    assert body["cache_hit"] is False
    assert body["data_source"] == "openstreetmap-overpass"
    assert call_counter["count"] == 1
    assert body["counts"] == {
        "competitors": 2,
        "demand_anchors": 1,
        "complementary": 1,
        "total": 4,
    }

    # Competitors should be sorted nearest-first (Glen's Bakehouse ~248m before Third Wave ~55m -> wait: Third Wave is closer!)
    competitors = body["pois"]["competitors"]
    assert competitors[0]["distance_m"] <= competitors[1]["distance_m"]
    assert competitors[0]["name"] == "Third Wave Coffee"
    assert competitors[0]["osm_type"] == "amenity:cafe"
    assert competitors[1]["name"] == "Glen's Bakehouse"
    assert competitors[1]["osm_type"] == "amenity:bakery"

    assert body["pois"]["demand_anchors"][0]["name"] == "Indiranagar Metro Station"
    assert body["pois"]["complementary"][0]["name"] == "Blossoms Book House"

    # Second identical call -> serves from SQLite cache (cache_hit=True, no Overpass hit)
    second = isolated_client.post(
        "/api/v1/spatial/scan",
        json={
            "lat": 12.9784,
            "lng": 77.6412,
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": "Bengaluru",
        },
    )
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["cache_hit"] is True
    assert second_body["data_source"] == "sqlite-cache"
    assert second_body["counts"] == body["counts"]
    assert call_counter["count"] == 1

    # Third call within quantized 0.001-degree grid also hits SQLite cache
    quantized = isolated_client.post(
        "/api/v1/spatial/scan",
        json={
            "lat": 12.97844,
            "lng": 77.64124,
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": "Bengaluru",
        },
    )
    assert quantized.status_code == 200
    assert quantized.json()["cache_hit"] is True
    assert call_counter["count"] == 1

    # Jaipur (accepted India city, distinct location) -> misses cache and hits Overpass
    jaipur = isolated_client.post(
        "/api/v1/spatial/scan",
        json={
            "lat": 26.9124,
            "lng": 75.7873,
            "radius_m": 1200,
            "business_category": "retail",
            "city_name": "Jaipur",
        },
    )
    assert jaipur.status_code == 200
    assert jaipur.json()["cache_hit"] is False
    assert call_counter["count"] == 2


def test_overpass_unreachable_returns_503(
    isolated_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    def failing_transport(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(504, text="Gateway Timeout")

    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(failing_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(overpass_service.httpx, "AsyncClient", mock_client_factory)

    response = isolated_client.post(
        "/api/v1/spatial/scan",
        json={
            "lat": 17.4435,
            "lng": 78.3808,
            "radius_m": 1000,
            "business_category": "tech_coworking",
            "city_name": "Hyderabad",
        },
    )
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "overpass_unavailable"
