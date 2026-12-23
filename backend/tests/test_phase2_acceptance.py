from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db import postgis_store  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import spatial as spatial_router  # noqa: E402
from app.services import isochrone_service, overpass_service, worldpop_service  # noqa: E402
from app.services.pilot_cities import PILOT_CITIES  # noqa: E402
from scripts.ingest_geofabrik import (  # noqa: E402
    DEFAULT_SNAPSHOT_DIR,
    ingest_snapshot_file,
)
from scripts.ingest_worldpop import (  # noqa: E402
    ingest_worldpop_snapshot_file,
)

PILOT_PINS = {
    "lucknow": {"lat": 26.8467, "lng": 80.9462, "city_name": "Lucknow"},
    "jaipur": {"lat": 26.9124, "lng": 75.7873, "city_name": "Jaipur"},
}


def _snapshot_to_overpass_elements(city_slug: str) -> List[Dict[str, Any]]:
    """Convert curated pilot snapshot records into Overpass-like elements."""
    raw = json.loads(
        (DEFAULT_SNAPSHOT_DIR / f"{city_slug}.json").read_text(encoding="utf-8")
    )
    elements: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw):
        elements.append(
            {
                "type": "node",
                "id": 100000 + idx,
                "lat": item["lat"],
                "lon": item["lng"],
                "tags": item.get("tags", {}),
            }
        )
    return elements


def _install_overpass_mock(
    monkeypatch: pytest.MonkeyPatch,
    elements: List[Dict[str, Any]],
    calls: Dict[str, int],
) -> None:
    def fake_transport(_request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(200, json={"elements": elements})

    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(overpass_service.httpx, "AsyncClient", mock_client_factory)


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ORS_API_KEY", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "phase2_acceptance.db"))
    worldpop_service.reset_worldpop_snapshot_cache()
    isochrone_service.reset_isochrone_cache()
    postgis_store.close_postgis_pool()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        worldpop_service.reset_worldpop_snapshot_cache()
        isochrone_service.reset_isochrone_cache()
        postgis_store.close_postgis_pool()


def test_rent_estimate_vs_user_override_and_memo_citation(
    isolated_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    calls = {"count": 0}
    _install_overpass_mock(
        monkeypatch, _snapshot_to_overpass_elements("lucknow"), calls
    )

    analyze_resp = isolated_client.post(
        "/api/v1/spatial/analyze",
        json={
            "lat": PILOT_PINS["lucknow"]["lat"],
            "lng": PILOT_PINS["lucknow"]["lng"],
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": "Lucknow",
            "service_mode": "walk_in",
        },
    )
    assert analyze_resp.status_code == 200
    analyzed = analyze_resp.json()
    rent = analyzed["scoring"]["estimated_rent_inr_sqft"]
    assert rent["source"] == "model_estimate"
    assert rent["effective_rent_inr_sqft"] == rent["mid"]
    assert rent["user_quoted_inr_sqft"] is None
    assert rent["delta_vs_estimate_pct"] is None
    assert rent["is_model_estimate"] is True
    assert "Model estimate only" in rent["disclaimer"]

    rescore_resp = isolated_client.post(
        "/api/v1/spatial/rescore",
        json={
            "lat": PILOT_PINS["lucknow"]["lat"],
            "lng": PILOT_PINS["lucknow"]["lng"],
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": "Lucknow",
            "service_mode": "walk_in",
            "weights": analyzed["scoring"]["factor_breakdown"]["normalized_weights"],
            "user_rent_inr_sqft": 92,
        },
    )
    assert rescore_resp.status_code == 200
    rescored = rescore_resp.json()
    quoted = rescored["scoring"]["estimated_rent_inr_sqft"]
    assert calls["count"] == 1  # zero Overpass calls on rescore
    assert quoted["source"] == "user_quoted"
    assert quoted["user_quoted_inr_sqft"] == 92.0
    assert quoted["effective_rent_inr_sqft"] == 92.0
    assert quoted["is_model_estimate"] is False
    expected_delta = round(((92.0 - quoted["mid"]) / quoted["mid"]) * 100.0, 1)
    assert quoted["delta_vs_estimate_pct"] == expected_delta
    assert "₹92/sq.ft/mo" in quoted["disclaimer"]

    memo_resp = isolated_client.post(
        "/api/v1/ai/investment-memo",
        json={"site_analysis": rescored},
    )
    assert memo_resp.status_code == 200
    memo = memo_resp.json()
    memo_text = json.dumps(memo, ensure_ascii=False)
    assert "₹92/sq.ft/mo" in memo_text
    assert "User-quoted" in memo_text


@pytest.mark.parametrize("city_slug", ["lucknow", "jaipur"])
def test_cafe_vs_cloud_kitchen_same_pin_offline(
    city_slug: str,
    isolated_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    pin = PILOT_PINS[city_slug]
    calls = {"count": 0}
    _install_overpass_mock(
        monkeypatch, _snapshot_to_overpass_elements(city_slug), calls
    )
    monkeypatch.setenv("ISOCHRONE_PROVIDER", "fallback")

    cafe_resp = isolated_client.post(
        "/api/v1/spatial/analyze",
        json={
            "lat": pin["lat"],
            "lng": pin["lng"],
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": pin["city_name"],
            "service_mode": "walk_in",
        },
    )
    assert cafe_resp.status_code == 200
    cafe = cafe_resp.json()

    kitchen_resp = isolated_client.post(
        "/api/v1/spatial/analyze",
        json={
            "lat": pin["lat"],
            "lng": pin["lng"],
            "radius_m": 1000,
            "business_category": "cloud_kitchen",
            "city_name": pin["city_name"],
            "service_mode": "delivery",
            "travel_time_min": 15,
        },
    )
    assert kitchen_resp.status_code == 200
    kitchen = kitchen_resp.json()

    cafe_scoring = cafe["scoring"]
    kitchen_scoring = kitchen["scoring"]

    assert cafe_scoring["viability_score"] != kitchen_scoring["viability_score"]
    assert (
        cafe_scoring["category_profile"]["default_weights"]
        != kitchen_scoring["category_profile"]["default_weights"]
    )
    assert (
        cafe_scoring["category_profile"]["decay_lambdas"]
        != kitchen_scoring["category_profile"]["decay_lambdas"]
    )

    assert cafe["catchment"]["mode"] == "walk_in"
    assert kitchen["catchment"]["mode"] == "delivery"
    assert kitchen["catchment"]["travel_time_min"] == 15
    assert kitchen["catchment"]["polygon"]["type"] in ("Polygon", "MultiPolygon")
    assert cafe["catchment"]["polygon"] is None

    assert (
        cafe_scoring["cluster_dynamics"]["agglomeration_bonus"]
        != kitchen_scoring["cluster_dynamics"]["agglomeration_bonus"]
    )
    assert (
        cafe_scoring["cluster_dynamics"]["explanation"]
        != kitchen_scoring["cluster_dynamics"]["explanation"]
    )
    assert (
        cafe_scoring["estimated_rent_inr_sqft"]["mid"]
        != kitchen_scoring["estimated_rent_inr_sqft"]["mid"]
    )

    for body in (cafe, kitchen):
        population = body["scoring"]["population"]
        assert population is not None
        assert population["source"] == "worldpop-pilot-grid"
        assert population["estimated_population"] > 0
        assert population["density_per_sqkm"] > 0


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires live PostGIS")
def test_live_postgis_same_pin_cafe_vs_cloud_kitchen(
    monkeypatch: pytest.MonkeyPatch,
):
    dsn = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.delenv("ORS_API_KEY", raising=False)
    monkeypatch.setenv("ISOCHRONE_PROVIDER", "fallback")
    postgis_store.close_postgis_pool()
    worldpop_service.reset_worldpop_snapshot_cache()
    isochrone_service.reset_isochrone_cache()

    overpass_calls = {"count": 0}

    async def fail_if_overpass_called(*_args, **_kwargs):
        overpass_calls["count"] += 1
        raise AssertionError("Overpass must not be called for PostGIS pilot cities")

    try:
        postgis_store.init_postgis_pool(dsn=dsn, initialize_schema=True)
        for slug in ("lucknow", "jaipur"):
            ingest_snapshot_file(
                snapshot_path=DEFAULT_SNAPSHOT_DIR / f"{slug}.json",
                city_slug=slug,
                city_bbox=PILOT_CITIES[slug]["bbox"],
            )
            ingest_worldpop_snapshot_file(slug)

        monkeypatch.setattr(spatial_router, "fetch_spatial_pois", fail_if_overpass_called)
        monkeypatch.setenv("LOCENTIS_DB_PATH", ":memory:")

        with TestClient(app) as client:
            for slug, pin in PILOT_PINS.items():
                cafe_resp = client.post(
                    "/api/v1/spatial/analyze",
                    json={
                        "lat": pin["lat"],
                        "lng": pin["lng"],
                        "radius_m": 1000,
                        "business_category": "cafe_fnb",
                        "city_name": pin["city_name"],
                        "service_mode": "walk_in",
                    },
                )
                assert cafe_resp.status_code == 200
                cafe = cafe_resp.json()

                kitchen_resp = client.post(
                    "/api/v1/spatial/analyze",
                    json={
                        "lat": pin["lat"],
                        "lng": pin["lng"],
                        "radius_m": 1000,
                        "business_category": "cloud_kitchen",
                        "city_name": pin["city_name"],
                        "service_mode": "delivery",
                        "travel_time_min": 15,
                    },
                )
                assert kitchen_resp.status_code == 200
                kitchen = kitchen_resp.json()

                assert cafe["data_source"] == "postgis-geofabrik"
                assert kitchen["data_source"] == "postgis-geofabrik"
                assert cafe["scoring"]["population"]["source"] == "worldpop-postgis"
                assert kitchen["scoring"]["population"]["source"] == "worldpop-postgis"
                assert (
                    cafe["scoring"]["viability_score"]
                    != kitchen["scoring"]["viability_score"]
                )
                assert cafe["catchment"]["mode"] == "walk_in"
                assert kitchen["catchment"]["mode"] == "delivery"
                assert kitchen["catchment"]["polygon"] is not None
                assert (
                    cafe["scoring"]["cluster_dynamics"]["explanation"]
                    != kitchen["scoring"]["cluster_dynamics"]["explanation"]
                )

        assert overpass_calls["count"] == 0
    finally:
        postgis_store.close_postgis_pool()
