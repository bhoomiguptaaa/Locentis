from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.services import overpass_service  # noqa: E402
from app.services.rate_limiter import reset_ai_rate_limiter  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "discovery_test.db"))
    reset_ai_rate_limiter()
    with TestClient(app) as test_client:
        yield test_client
    reset_ai_rate_limiter()


def test_auto_precomputation_and_top10_search(client: TestClient):
    first_res = client.post(
        "/api/v1/discovery/search",
        json={"city_slug": "lucknow", "business_category": "cafe_fnb"},
    )
    assert first_res.status_code == 200
    first_data = first_res.json()

    assert first_data["city_slug"] == "lucknow"
    assert first_data["business_category"] == "cafe_fnb"
    assert first_data["service_mode"] == "walk_in"
    assert first_data["resolution"] == 8
    assert first_data["auto_precomputed"] is True
    assert first_data["total_hexes_evaluated"] >= 40
    assert len(first_data["top_areas"]) == 10

    ranks = [area["rank"] for area in first_data["top_areas"]]
    assert ranks == list(range(1, 11))

    scores = [area["viability_score"] for area in first_data["top_areas"]]
    assert scores == sorted(scores, reverse=True)

    for area in first_data["top_areas"]:
        assert area["budget_fit"] == "no_budget_set"
        assert area["reasons"] and area["risks"]
        assert area["estimated_break_even_orders_day"] > 0.0
        assert area["financial_verdict"] in ("VIABLE", "MARGINAL", "HIGH_RENT_RISK")

    second_res = client.post(
        "/api/v1/discovery/search",
        json={"city_slug": "lucknow", "business_category": "cafe_fnb"},
    )
    assert second_res.status_code == 200
    second_data = second_res.json()
    assert second_data["auto_precomputed"] is False
    assert [a["hex_id"] for a in second_data["top_areas"]] == [
        a["hex_id"] for a in first_data["top_areas"]
    ]


def test_category_differentiation_walkin_vs_delivery(client: TestClient):
    cafe_res = client.post(
        "/api/v1/discovery/search",
        json={"city_slug": "lucknow", "business_category": "cafe_fnb"},
    )
    kitchen_res = client.post(
        "/api/v1/discovery/search",
        json={"city_slug": "lucknow", "business_category": "cloud_kitchen"},
    )
    assert cafe_res.status_code == 200
    assert kitchen_res.status_code == 200

    cafe = cafe_res.json()
    kitchen = kitchen_res.json()
    assert cafe["service_mode"] == "walk_in"
    assert kitchen["service_mode"] == "delivery"

    cafe_top1 = cafe["top_areas"][0]
    kitchen_top1 = kitchen["top_areas"][0]
    assert cafe_top1["hex_id"] != kitchen_top1["hex_id"]
    assert cafe_top1["locality_label"] != kitchen_top1["locality_label"]
    assert cafe_top1["effective_area_sqft"] != kitchen_top1["effective_area_sqft"]
    assert cafe_top1["estimated_rent_mid"] != kitchen_top1["estimated_rent_mid"]
    assert cafe_top1["reasons"] != kitchen_top1["reasons"]


def test_budget_and_area_filtering_and_fallback_tagging(client: TestClient):
    strict_res = client.post(
        "/api/v1/discovery/search",
        json={
            "city_slug": "lucknow",
            "business_category": "cafe_fnb",
            "max_monthly_rent_inr": 56000,
            "include_over_budget_fallback": False,
        },
    )
    assert strict_res.status_code == 200
    strict_data = strict_res.json()
    assert strict_data["hexes_within_budget"] > 0
    assert len(strict_data["top_areas"]) == min(10, strict_data["hexes_within_budget"])

    for area in strict_data["top_areas"]:
        assert area["budget_fit"] == "within_budget"
        assert area["effective_monthly_rent_inr"] <= 56000.0
        assert area["locality_label"] not in ("Hazratganj Core", "Hazratganj (N)")
        assert area["rent_budget_utilization_pct"] is not None
        assert area["rent_budget_utilization_pct"] <= 100.0

    # Also test tight ₹45,000 cap with a smaller 700 sq.ft footprint
    compact_res = client.post(
        "/api/v1/discovery/search",
        json={
            "city_slug": "lucknow",
            "business_category": "cafe_fnb",
            "max_monthly_rent_inr": 45000,
            "area_sqft": 700,
            "include_over_budget_fallback": False,
        },
    )
    assert compact_res.status_code == 200
    compact_data = compact_res.json()
    assert compact_data["hexes_within_budget"] > 0
    for area in compact_data["top_areas"]:
        assert area["budget_fit"] == "within_budget"
        assert area["effective_area_sqft"] == 700
        assert area["effective_monthly_rent_inr"] <= 45000.0
        assert area["locality_label"] not in ("Hazratganj Core", "Hazratganj (N)")

    area_res = client.post(
        "/api/v1/discovery/search",
        json={
            "city_slug": "lucknow",
            "business_category": "cafe_fnb",
            "area_sqft": 1500,
        },
    )
    assert area_res.status_code == 200
    for area in area_res.json()["top_areas"]:
        assert area["effective_area_sqft"] == 1500
        assert area["effective_monthly_rent_inr"] == round(
            area["estimated_rent_mid"] * 1500,
            2,
        )

    impossible_res = client.post(
        "/api/v1/discovery/search",
        json={
            "city_slug": "lucknow",
            "business_category": "cafe_fnb",
            "max_monthly_rent_inr": 5000,
            "include_over_budget_fallback": True,
        },
    )
    assert impossible_res.status_code == 200
    impossible_data = impossible_res.json()
    assert impossible_data["hexes_within_budget"] == 0
    assert len(impossible_data["top_areas"]) == 10
    assert all(a["budget_fit"] == "over_budget" for a in impossible_data["top_areas"])


def test_hex_grid_geojson_aligns_with_search(client: TestClient):
    search_res = client.post(
        "/api/v1/discovery/search",
        json={
            "city_slug": "jaipur",
            "business_category": "cafe_fnb",
            "max_monthly_rent_inr": 55000,
        },
    )
    grid_res = client.get(
        "/api/v1/discovery/hex-grid",
        params={
            "city_slug": "jaipur",
            "business_category": "cafe_fnb",
            "max_monthly_rent_inr": 55000,
        },
    )
    assert search_res.status_code == 200
    assert grid_res.status_code == 200

    search_top = search_res.json()["top_areas"]
    grid_data = grid_res.json()

    assert grid_data["type"] == "FeatureCollection"
    assert grid_data["city_slug"] == "jaipur"
    assert grid_data["total_hexes"] == len(grid_data["features"])
    assert grid_data["score_min"] <= grid_data["score_max"]

    top10_features = [f for f in grid_data["features"] if f["properties"]["is_top_10"]]
    assert len(top10_features) == 10
    top10_features.sort(key=lambda f: f["properties"]["rank"])

    assert [f["properties"]["rank"] for f in top10_features] == list(range(1, 11))
    assert [f["properties"]["hex_id"] for f in top10_features] == [
        area["hex_id"] for area in search_top
    ]

    for feat in grid_data["features"][:10]:
        geom = feat["geometry"]
        assert geom["type"] == "Polygon"
        ring = geom["coordinates"][0]
        assert ring[0] == ring[-1]


def test_zero_pin_shortlist_and_compare_without_overpass(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    async def fail_overpass(*_args, **_kwargs):
        raise AssertionError("Overpass should never be called when shortlisting a hex")

    monkeypatch.setattr(overpass_service, "fetch_spatial_pois", fail_overpass)

    search_res = client.post(
        "/api/v1/discovery/search",
        json={"city_slug": "lucknow", "business_category": "cafe_fnb"},
    )
    assert search_res.status_code == 200
    top_areas = search_res.json()["top_areas"]
    hex_1, hex_2 = top_areas[0], top_areas[1]

    res_1 = client.post(
        "/api/v1/discovery/shortlist-hex",
        json={
            "hex_id": hex_1["hex_id"],
            "city_slug": "lucknow",
            "business_category": "cafe_fnb",
            "user_rent_inr_sqft": 70.0,
            "notes": "Corner plot near main intersection",
        },
    )
    res_2 = client.post(
        "/api/v1/discovery/shortlist-hex",
        json={
            "hex_id": hex_2["hex_id"],
            "city_slug": "lucknow",
            "business_category": "cafe_fnb",
            "area_sqft": 950,
        },
    )
    assert res_1.status_code == 201
    assert res_2.status_code == 201

    saved_1 = res_1.json()
    saved_2 = res_2.json()
    assert saved_1["city_name"] == "Lucknow"
    assert saved_1["estimated_rent_mid"] == 70.0
    assert saved_2["unit_economics"]["inputs"]["area_sqft"] == 950

    list_res = client.get("/api/v1/shortlist")
    assert list_res.status_code == 200
    saved_ids = {item["id"] for item in list_res.json()}
    assert {saved_1["id"], saved_2["id"]}.issubset(saved_ids)

    compare_res = client.post(
        "/api/v1/shortlist/compare",
        json={"site_ids": [saved_1["id"], saved_2["id"]]},
    )
    assert compare_res.status_code == 200
    compare_data = compare_res.json()
    assert compare_data["ai_verdict"]["recommended_site_id"] in {
        saved_1["id"],
        saved_2["id"],
    }
    assert compare_data["ai_verdict"]["source"] == "deterministic-analyst"

    missing_res = client.post(
        "/api/v1/discovery/shortlist-hex",
        json={
            "hex_id": "nonexistent_hex_id",
            "city_slug": "lucknow",
            "business_category": "cafe_fnb",
        },
    )
    assert missing_res.status_code == 404


def test_discovery_coverage_endpoint(client: TestClient):
    # Pre-seed one city/category via search
    search_res = client.post(
        "/api/v1/discovery/search",
        json={"city_slug": "jaipur", "business_category": "cloud_kitchen"},
    )
    assert search_res.status_code == 200

    cov_res = client.get("/api/v1/discovery/coverage")
    assert cov_res.status_code == 200
    cov = cov_res.json()

    by_slug = {c["city_slug"]: c for c in cov["cities"]}
    assert set(by_slug.keys()) == {"lucknow", "jaipur"}
    assert by_slug["jaipur"]["ready"] is True
    assert by_slug["jaipur"]["unique_hexes"] >= 40
    assert by_slug["jaipur"]["total_records"] >= 40
    assert by_slug["jaipur"]["resolution"] == 8
    assert by_slug["lucknow"]["ready"] is False
    assert cov["total_precomputed_rows"] == by_slug["jaipur"]["total_records"]
