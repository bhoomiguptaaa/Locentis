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
from app.models.schemas import PopulationMetrics  # noqa: E402
from app.routers import spatial as spatial_router  # noqa: E402
from app.services import overpass_service, worldpop_service  # noqa: E402
from app.services.pilot_cities import PILOT_CITIES, is_point_in_bbox  # noqa: E402
from app.services.scoring_service import CATEGORY_PROFILES, score_site  # noqa: E402
from app.services.worldpop_service import (  # noqa: E402
    classify_density_tier,
    estimate_catchment_population,
    reset_worldpop_snapshot_cache,
)
from scripts.ingest_worldpop import (  # noqa: E402
    DEFAULT_WORLDPOP_SNAPSHOT_DIR,
    ingest_worldpop_snapshot_file,
    load_worldpop_snapshot,
)


def _make_poi(
    poi_id: str,
    name: str,
    bucket: str,
    osm_type: str,
    lat: float,
    lng: float,
    distance_m: float,
) -> Dict[str, Any]:
    return {
        "id": poi_id,
        "name": name,
        "bucket": bucket,
        "osm_type": osm_type,
        "lat": lat,
        "lng": lng,
        "distance_m": distance_m,
    }


@pytest.fixture(autouse=True)
def clean_worldpop_state(monkeypatch: pytest.MonkeyPatch):
    reset_worldpop_snapshot_cache()
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    postgis_store.close_postgis_pool()
    try:
        yield
    finally:
        reset_worldpop_snapshot_cache()
        postgis_store.close_postgis_pool()


def test_worldpop_pilot_snapshots_load_and_validate():
    for slug in ("lucknow", "jaipur"):
        snapshot_path = DEFAULT_WORLDPOP_SNAPSHOT_DIR / f"{slug}.json"
        assert snapshot_path.exists(), f"Missing WorldPop snapshot: {snapshot_path}"
        cells = load_worldpop_snapshot(snapshot_path, city_slug=slug)
        assert len(cells) >= 45
        bbox = PILOT_CITIES[slug]["bbox"]
        for cell in cells:
            assert is_point_in_bbox(cell["lat"], cell["lng"], bbox)
            assert cell["population"] > 0
            assert cell["cell_area_sqkm"] > 0


def test_estimate_catchment_population_pilot_and_fallback():
    # Walk-in radius in Hazratganj, Lucknow
    walkin_pop = estimate_catchment_population(
        lat=26.8467,
        lng=80.9462,
        radius_m=1000,
        area_sqkm=3.14,
        city_name="Lucknow",
    )
    assert walkin_pop["source"] == "worldpop-pilot-grid"
    assert walkin_pop["cells_sampled"] >= 1
    assert walkin_pop["density_per_sqkm"] >= 8000
    assert walkin_pop["estimated_population"] > 20000
    assert walkin_pop["density_tier"] == classify_density_tier(
        walkin_pop["density_per_sqkm"]
    )

    # Delivery polygon over Old Lucknow / Chowk + Hazratganj
    delivery_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [80.905, 26.835],
                [80.960, 26.835],
                [80.960, 26.880],
                [80.905, 26.880],
                [80.905, 26.835],
            ]
        ],
    }
    delivery_pop = estimate_catchment_population(
        lat=26.855,
        lng=80.930,
        radius_m=2200,
        area_sqkm=9.5,
        polygon=delivery_poly,
        city_name="Lucknow",
    )
    assert delivery_pop["source"] == "worldpop-pilot-grid"
    assert delivery_pop["cells_sampled"] >= 3
    assert delivery_pop["estimated_population"] > walkin_pop["estimated_population"]

    # Non-pilot city fallback (Pune)
    pune_pop = estimate_catchment_population(
        lat=18.5204,
        lng=73.8567,
        radius_m=1000,
        area_sqkm=3.14,
        city_name="Pune",
    )
    assert pune_pop["source"] == "urban-density-estimate"
    assert pune_pop["cells_sampled"] == 0
    assert pune_pop["density_per_sqkm"] == 12200
    assert pune_pop["estimated_population"] == int(round(12200 * 3.14))


def test_population_demand_monotonicity_and_category_sensitivity():
    assert CATEGORY_PROFILES["cloud_kitchen"]["population_demand_share"] > (
        CATEGORY_PROFILES["cafe_fnb"]["population_demand_share"]
    )

    sparse_pois = {
        "competitors": [],
        "demand_anchors": [
            _make_poi("a/1", "Small Plaza", "demand_anchors", "office", 26.85, 80.94, 420.0)
        ],
        "complementary": [],
    }
    low_pop = PopulationMetrics(
        estimated_population=8500,
        density_per_sqkm=2800,
        density_tier="low",
        cells_sampled=2,
        dataset_year=2020,
        source="worldpop-pilot-grid",
    )
    high_pop = PopulationMetrics(
        estimated_population=82000,
        density_per_sqkm=26000,
        density_tier="very_high",
        cells_sampled=4,
        dataset_year=2020,
        source="worldpop-pilot-grid",
    )

    ck_low = score_site(
        26.85,
        80.94,
        1000,
        "cloud_kitchen",
        sparse_pois,
        city_name="Lucknow",
        population=low_pop,
    )
    ck_high = score_site(
        26.85,
        80.94,
        1000,
        "cloud_kitchen",
        sparse_pois,
        city_name="Lucknow",
        population=high_pop,
    )
    cafe_low = score_site(
        26.85,
        80.94,
        1000,
        "cafe_fnb",
        sparse_pois,
        city_name="Lucknow",
        population=low_pop,
    )
    cafe_high = score_site(
        26.85,
        80.94,
        1000,
        "cafe_fnb",
        sparse_pois,
        city_name="Lucknow",
        population=high_pop,
    )

    ck_lift = (
        ck_high.factor_breakdown.sub_scores.demand_pull
        - ck_low.factor_breakdown.sub_scores.demand_pull
    )
    cafe_lift = (
        cafe_high.factor_breakdown.sub_scores.demand_pull
        - cafe_low.factor_breakdown.sub_scores.demand_pull
    )

    assert ck_lift > 15.0
    assert cafe_lift > 4.0
    assert ck_lift > cafe_lift
    assert ck_high.population is not None
    assert ck_high.population.density_tier == "very_high"


def test_analyze_and_ai_memo_include_worldpop_telemetry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "worldpop_api.db"))

    delivery_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [80.935, 26.835],
                [80.960, 26.835],
                [80.960, 26.860],
                [80.935, 26.860],
                [80.935, 26.835],
            ]
        ],
    }

    async def fake_isochrone(lat: float, lng: float, travel_time_min: int = 15, **_kw):
        _ = (lat, lng)
        return {
            "provider": "valhalla",
            "travel_time_min": travel_time_min,
            "area_sqkm": 4.2,
            "effective_radius_m": 1156,
            "max_radius_m": 1800,
            "polygon": delivery_poly,
        }

    overpass_elements = [
        {
            "type": "node",
            "id": 101,
            "lat": 26.8475,
            "lon": 80.9468,
            "tags": {"name": "Hazratganj Roasters", "amenity": "cafe"},
        },
        {
            "type": "node",
            "id": 102,
            "lat": 26.8490,
            "lon": 80.9455,
            "tags": {"name": "Metro Tower", "office": "company"},
        },
        {
            "type": "node",
            "id": 103,
            "lat": 26.8452,
            "lon": 80.9480,
            "tags": {"name": "Ganj Apartments", "building": "apartments"},
        },
    ]

    def fake_overpass(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"elements": overpass_elements})

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(spatial_router, "get_delivery_isochrone", fake_isochrone)
    monkeypatch.setattr(
        overpass_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(
            *a, transport=httpx.MockTransport(fake_overpass), **kw
        ),
    )

    with TestClient(app) as client:
        walkin_resp = client.post(
            "/api/v1/spatial/analyze",
            json={
                "lat": 26.8467,
                "lng": 80.9462,
                "radius_m": 1000,
                "business_category": "cafe_fnb",
                "city_name": "Lucknow",
                "service_mode": "walk_in",
            },
        )
        assert walkin_resp.status_code == 200
        walkin_body = walkin_resp.json()
        walkin_pop = walkin_body["scoring"]["population"]
        assert walkin_pop["source"] == "worldpop-pilot-grid"
        assert walkin_pop["estimated_population"] > 0
        assert walkin_pop["density_per_sqkm"] > 0
        assert walkin_pop["dataset_year"] == 2020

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
        delivery_body = delivery_resp.json()
        assert delivery_body["scoring"]["population"]["source"] == "worldpop-pilot-grid"

        memo_resp = client.post(
            "/api/v1/ai/investment-memo",
            json={"site_analysis": delivery_body},
        )
        assert memo_resp.status_code == 200
        memo = memo_resp.json()
        assert memo["source"] == "deterministic-analyst"
        assert "people/km" in memo["micro_location_thesis"]


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires live PostGIS")
def test_worldpop_live_postgis_queries_and_coverage(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", dsn)
    postgis_store.close_postgis_pool()

    try:
        postgis_store.init_postgis_pool(dsn=dsn, initialize_schema=True)
        postgis_store.init_postgis_schema()

        lucknow_cells = ingest_worldpop_snapshot_file("lucknow")
        jaipur_cells = ingest_worldpop_snapshot_file("jaipur")
        assert lucknow_cells >= 45
        assert jaipur_cells >= 45

        stats = postgis_store.get_worldpop_city_stats()
        assert stats.get("lucknow", 0) >= 45
        assert stats.get("jaipur", 0) >= 45

        radius_agg = postgis_store.query_worldpop_in_radius(
            lat=26.8467, lng=80.9462, radius_m=1500
        )
        assert radius_agg["cells_sampled"] >= 2
        assert radius_agg["total_population"] > 25000

        poly = {
            "type": "Polygon",
            "coordinates": [
                [
                    [80.905, 26.835],
                    [80.960, 26.835],
                    [80.960, 26.880],
                    [80.905, 26.880],
                    [80.905, 26.835],
                ]
            ],
        }
        poly_agg = postgis_store.query_worldpop_in_polygon(poly)
        assert poly_agg["cells_sampled"] >= 3
        assert poly_agg["total_population"] >= radius_agg["total_population"]

        pop = worldpop_service.estimate_catchment_population(
            lat=26.8467,
            lng=80.9462,
            radius_m=1500,
            area_sqkm=7.07,
            city_name="Lucknow",
        )
        assert pop["source"] == "worldpop-postgis"

        with TestClient(app) as client:
            cov_resp = client.get("/api/v1/spatial/coverage")
            assert cov_resp.status_code == 200
            by_slug = {c["slug"]: c for c in cov_resp.json()["pilot_cities"]}
            assert by_slug["lucknow"]["worldpop_cells"] >= 45
            assert by_slug["jaipur"]["worldpop_cells"] >= 45
    finally:
        postgis_store.close_postgis_pool()
