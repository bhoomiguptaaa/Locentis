from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.models.schemas import ScoringWeights  # noqa: E402
from app.services import overpass_service  # noqa: E402
from app.services.overpass_service import (  # noqa: E402
    build_overpass_query,
    classify_osm_tags,
)
from app.services.scoring_service import CATEGORY_PROFILES, score_site  # noqa: E402


def _make_poi(
    poi_id: str,
    name: str,
    bucket: str,
    osm_type: str,
    lat: float,
    lng: float,
    distance_m: float,
):
    return {
        "id": poi_id,
        "name": name,
        "bucket": bucket,
        "osm_type": osm_type,
        "lat": lat,
        "lng": lng,
        "distance_m": distance_m,
    }


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide a FastAPI TestClient wired to an isolated temporary SQLite database."""
    test_db = tmp_path / "test_scoring.db"
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(test_db))
    with TestClient(app) as client:
        yield client


def test_distance_decay_anchor_monotonicity():
    origin_lat, origin_lng = 12.9784, 77.6412

    close_result = score_site(
        lat=origin_lat,
        lng=origin_lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois={
            "competitors": [],
            "demand_anchors": [
                _make_poi(
                    "node/1",
                    "Indiranagar Metro",
                    "demand_anchors",
                    "railway:station",
                    12.9790,
                    77.6420,
                    100.0,
                )
            ],
            "complementary": [],
        },
        city_name="Bengaluru",
    )

    distant_result = score_site(
        lat=origin_lat,
        lng=origin_lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois={
            "competitors": [],
            "demand_anchors": [
                _make_poi(
                    "node/1",
                    "Distant Metro",
                    "demand_anchors",
                    "railway:station",
                    12.9850,
                    77.6450,
                    900.0,
                )
            ],
            "complementary": [],
        },
        city_name="Bengaluru",
    )

    assert (
        close_result.factor_breakdown.sub_scores.demand_pull
        > distant_result.factor_breakdown.sub_scores.demand_pull
    )
    assert close_result.viability_score > distant_result.viability_score


def test_hyper_local_cannibalization_triggers_flag_and_penalty():
    origin_lat, origin_lng = 19.0600, 72.8295

    close_comp = score_site(
        lat=origin_lat,
        lng=origin_lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois={
            "competitors": [
                _make_poi(
                    "node/10",
                    "Next-Door Cafe",
                    "competitors",
                    "amenity:cafe",
                    19.0608,
                    72.8300,
                    150.0,
                )
            ],
            "demand_anchors": [
                _make_poi(
                    "node/20",
                    "Bandra Station",
                    "demand_anchors",
                    "railway:station",
                    19.0544,
                    72.8402,
                    600.0,
                )
            ],
            "complementary": [],
        },
        city_name="Mumbai",
    )

    far_comp = score_site(
        lat=origin_lat,
        lng=origin_lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois={
            "competitors": [
                _make_poi(
                    "node/10",
                    "Distant Cafe",
                    "competitors",
                    "amenity:cafe",
                    19.0660,
                    72.8350,
                    750.0,
                )
            ],
            "demand_anchors": [
                _make_poi(
                    "node/20",
                    "Bandra Station",
                    "demand_anchors",
                    "railway:station",
                    19.0544,
                    72.8402,
                    600.0,
                )
            ],
            "complementary": [],
        },
        city_name="Mumbai",
    )

    assert "HYPER_LOCAL_CANNIBALIZATION" in close_comp.risk_flags
    assert "HYPER_LOCAL_CANNIBALIZATION" not in far_comp.risk_flags
    assert close_comp.factor_breakdown.cannibalization_count == 1
    assert close_comp.factor_breakdown.cannibalization_penalty == 10.0
    assert (
        close_comp.factor_breakdown.sub_scores.competitive_headroom
        < far_comp.factor_breakdown.sub_scores.competitive_headroom
    )


def test_custom_weights_shift_score_and_contributions_sum_cleanly():
    pois = {
        "competitors": [
            _make_poi(
                "node/1",
                "Rival 1",
                "competitors",
                "amenity:cafe",
                18.5370,
                73.8940,
                120.0,
            ),
            _make_poi(
                "node/2",
                "Rival 2",
                "competitors",
                "amenity:cafe",
                18.5372,
                73.8945,
                180.0,
            ),
        ],
        "demand_anchors": [
            _make_poi(
                "node/3",
                "Tech Park",
                "demand_anchors",
                "office:it",
                18.5380,
                73.8950,
                250.0,
            ),
            _make_poi(
                "node/4",
                "Central Mall",
                "demand_anchors",
                "shop:mall",
                18.5390,
                73.8960,
                320.0,
            ),
        ],
        "complementary": [
            _make_poi(
                "node/5",
                "Bookstore",
                "complementary",
                "shop:books",
                18.5368,
                73.8939,
                160.0,
            )
        ],
    }

    demand_heavy = score_site(
        lat=18.5362,
        lng=73.8937,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=pois,
        city_name="Pune",
        weights=ScoringWeights(
            demand=0.70,
            competition=0.10,
            synergy=0.10,
            accessibility=0.10,
        ),
    )

    competition_heavy = score_site(
        lat=18.5362,
        lng=73.8937,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=pois,
        city_name="Pune",
        weights=ScoringWeights(
            demand=0.10,
            competition=0.70,
            synergy=0.10,
            accessibility=0.10,
        ),
    )

    # Normalized weights sum to 1.0 and contributions sum to viability_score
    for res in (demand_heavy, competition_heavy):
        nw = res.factor_breakdown.normalized_weights
        assert (nw.demand + nw.competition + nw.synergy + nw.accessibility) == pytest.approx(
            1.0, abs=1e-5
        )
        contrib = res.factor_breakdown.contributions
        total_contrib = (
            contrib.demand
            + contrib.competition
            + contrib.synergy
            + contrib.accessibility
        )
        assert total_contrib == pytest.approx(res.viability_score, abs=1e-5)

    assert competition_heavy.viability_score != demand_heavy.viability_score


def test_quadrant_partitioning_and_micro_direction():
    origin_lat, origin_lng = 26.9056, 75.8023

    result = score_site(
        lat=origin_lat,
        lng=origin_lng,
        radius_m=1000,
        business_category="retail",
        pois={
            "competitors": [
                _make_poi("c1", "NE Rival 1", "competitors", "shop:clothes", 26.9080, 75.8050, 350.0),
                _make_poi("c2", "NE Rival 2", "competitors", "shop:clothes", 26.9090, 75.8060, 450.0),
                _make_poi("c3", "SE Rival", "competitors", "shop:clothes", 26.9020, 75.8050, 420.0),
            ],
            "demand_anchors": [
                _make_poi("a1", "NW Metro", "demand_anchors", "railway:station", 26.9070, 75.8000, 220.0),
                _make_poi("a2", "NW Mall", "demand_anchors", "shop:mall", 26.9085, 75.7990, 360.0),
            ],
            "complementary": [
                _make_poi("s1", "SW Cafe", "complementary", "amenity:cafe", 26.9030, 75.8000, 300.0),
            ],
        },
        city_name="Jaipur",
    )

    assert result.quadrants["NE"].competitors == 2
    assert result.quadrants["SE"].competitors == 1
    assert result.quadrants["NW"].demand_anchors == 2
    assert result.quadrants["SW"].complementary == 1
    assert result.recommended_micro_direction == "NW"
    assert result.estimated_rent_inr_sqft.currency == "INR"
    assert result.estimated_rent_inr_sqft.is_model_estimate is True
    assert result.estimated_rent_inr_sqft.min < result.estimated_rent_inr_sqft.mid < result.estimated_rent_inr_sqft.max


def test_analyze_and_rescore_endpoints_with_mocked_overpass(
    isolated_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    overpass_elements = [
        {
            "type": "node",
            "id": 1,
            "lat": 12.9788,
            "lon": 77.6415,
            "tags": {"name": "Third Wave Coffee", "amenity": "cafe"},
        },
        {
            "type": "node",
            "id": 2,
            "lat": 12.9783,
            "lon": 77.6386,
            "tags": {"name": "Indiranagar Metro", "railway": "station"},
        },
        {
            "type": "way",
            "id": 3,
            "center": {"lat": 12.9795, "lon": 77.6432},
            "tags": {"name": "Sapna Book House", "shop": "books"},
        },
    ]

    calls = {"count": 0}

    def fake_transport(_request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(200, json={"elements": overpass_elements})

    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(overpass_service.httpx, "AsyncClient", mock_client_factory)

    analyze_resp = isolated_client.post(
        "/api/v1/spatial/analyze",
        json={
            "lat": 12.9784,
            "lng": 77.6412,
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": "Bengaluru",
        },
    )
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    assert calls["count"] == 1
    assert data["cache_hit"] is False
    assert data["counts"]["total"] == 3
    assert 0.0 <= data["scoring"]["viability_score"] <= 100.0
    assert data["scoring"]["recommended_micro_direction"] in {"NE", "NW", "SE", "SW"}
    assert data["scoring"]["estimated_rent_inr_sqft"]["unit"] == "₹/sq.ft/mo"

    # Rescore from SQLite cache with zero Overpass calls
    rescore_resp = isolated_client.post(
        "/api/v1/spatial/rescore",
        json={
            "lat": 12.9784,
            "lng": 77.6412,
            "radius_m": 1000,
            "business_category": "cafe_fnb",
            "city_name": "Bengaluru",
            "weights": {
                "demand": 0.1,
                "competition": 0.7,
                "synergy": 0.1,
                "accessibility": 0.1,
            },
        },
    )
    assert rescore_resp.status_code == 200
    rescored = rescore_resp.json()
    assert calls["count"] == 1
    assert rescored["cache_hit"] is True
    assert rescored["data_source"] == "sqlite-cache"
    assert rescored["scoring"]["viability_score"] != data["scoring"]["viability_score"]


def test_all_categories_have_distinct_profiles_and_endpoint(isolated_client: TestClient):
    resp = isolated_client.get("/api/v1/spatial/category-profiles")
    assert resp.status_code == 200
    profiles = resp.json()

    expected_categories = {
        "cafe_fnb",
        "cloud_kitchen",
        "retail",
        "tech_coworking",
        "health_wellness",
        "quick_commerce",
    }
    assert set(profiles.keys()) == expected_categories

    weight_tuples = set()
    decay_tuples = set()
    for cat in expected_categories:
        profile = profiles[cat]
        w = profile["default_weights"]
        weight_sum = w["demand"] + w["competition"] + w["synergy"] + w["accessibility"]
        assert abs(weight_sum - 1.0) < 1e-6
        weight_tuples.add((w["demand"], w["competition"], w["synergy"], w["accessibility"]))
        d = profile["decay_lambdas"]
        decay_tuples.add((d["demand"], d["competition"], d["synergy"]))

    assert len(weight_tuples) == len(expected_categories)
    assert len(decay_tuples) == len(expected_categories)
    assert profiles["cafe_fnb"]["default_mode"] == "walk_in"
    assert profiles["cloud_kitchen"]["default_mode"] == "delivery"
    assert profiles["cloud_kitchen"]["rent_tier_factor"] < 0.7


def test_cafe_fnb_agglomeration_optimal_hub_vs_oversaturated():
    origin_lat, origin_lng = 26.8467, 80.9462
    anchors = [
        _make_poi(
            "node/a1",
            "Hazratganj Metro",
            "demand_anchors",
            "railway:station",
            26.8495,
            80.9465,
            310.0,
        ),
        _make_poi(
            "node/a2",
            "Sahara Ganj Mall",
            "demand_anchors",
            "shop:mall",
            26.8518,
            80.9450,
            550.0,
        ),
    ]

    moderate_cafes = [
        _make_poi(
            f"node/c{i}",
            f"Cluster Cafe {i}",
            "competitors",
            "amenity:cafe",
            26.8485 + i * 0.0005,
            80.9475,
            260.0 + i * 45.0,
        )
        for i in range(6)
    ]
    oversaturated_cafes = [
        _make_poi(
            f"node/o{i}",
            f"Saturated Cafe {i}",
            "competitors",
            "amenity:cafe",
            26.8470 + (i % 9) * 0.0004,
            80.9465 + (i // 9) * 0.0004,
            120.0 + (i % 15) * 40.0,
        )
        for i in range(45)
    ]

    moderate_res = score_site(
        lat=origin_lat,
        lng=origin_lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois={
            "competitors": moderate_cafes,
            "demand_anchors": anchors,
            "complementary": [],
        },
        city_name="Lucknow",
    )
    saturated_res = score_site(
        lat=origin_lat,
        lng=origin_lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois={
            "competitors": oversaturated_cafes,
            "demand_anchors": anchors,
            "complementary": [],
        },
        city_name="Lucknow",
    )

    assert moderate_res.cluster_dynamics.cluster_state == "optimal_hub"
    assert moderate_res.cluster_dynamics.agglomeration_bonus > 0.0
    assert saturated_res.cluster_dynamics.cluster_state == "oversaturated"
    assert saturated_res.cluster_dynamics.agglomeration_bonus == 0.0
    assert "SATURATED_CATCHMENT" in saturated_res.risk_flags
    assert saturated_res.factor_breakdown.sub_scores.competitive_headroom < 20.0


def test_cafe_vs_cloud_kitchen_on_exact_same_pin():
    # Exact same POI dataset evaluated for cafe_fnb vs cloud_kitchen in Jaipur
    shared_pois = {
        "competitors": [
            _make_poi(
                f"node/r{i}",
                f"Peer Kitchen {i}",
                "competitors",
                "amenity:restaurant",
                26.9060 + i * 0.0008,
                75.8020,
                320.0 + i * 90.0,
            )
            for i in range(6)
        ],
        "demand_anchors": [
            _make_poi(
                "node/d1",
                "Ashok Marg Apartments",
                "demand_anchors",
                "building:apartments",
                26.9080,
                75.8050,
                720.0,
            ),
            _make_poi(
                "node/d2",
                "C-Scheme IT Towers",
                "demand_anchors",
                "office:it",
                26.9120,
                75.7960,
                780.0,
            ),
            _make_poi(
                "node/d3",
                "SMS Hospital",
                "demand_anchors",
                "amenity:hospital",
                26.8993,
                75.8152,
                840.0,
            ),
        ],
        "complementary": [
            _make_poi(
                "node/s1",
                "Fresh Mart",
                "complementary",
                "shop:supermarket",
                26.9050,
                75.8010,
                400.0,
            )
        ],
    }

    cafe_res = score_site(
        lat=26.9056,
        lng=75.8023,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=shared_pois,
        city_name="Jaipur",
    )
    kitchen_res = score_site(
        lat=26.9056,
        lng=75.8023,
        radius_m=1000,
        business_category="cloud_kitchen",
        pois=shared_pois,
        city_name="Jaipur",
    )

    assert cafe_res.viability_score != kitchen_res.viability_score
    assert (
        cafe_res.factor_breakdown.normalized_weights
        != kitchen_res.factor_breakdown.normalized_weights
    )
    assert cafe_res.cluster_dynamics.agglomeration_bonus > 0.0
    assert kitchen_res.cluster_dynamics.agglomeration_bonus == 0.0
    assert (
        kitchen_res.estimated_rent_inr_sqft.mid
        < cafe_res.estimated_rent_inr_sqft.mid
    )
    assert cafe_res.cluster_dynamics.explanation != kitchen_res.cluster_dynamics.explanation

    # Verify cloud_kitchen Overpass query & classification handle apartments, office=*, commercial
    ck_query = build_overpass_query(26.9056, 75.8023, 1000, "cloud_kitchen")
    assert 'nwr["office"]' in ck_query
    assert classify_osm_tags({"amenity": "food_court"}, "cloud_kitchen") == (
        "competitors",
        "amenity:food_court",
    )
    assert classify_osm_tags({"office": "consulting"}, "cloud_kitchen") == (
        "demand_anchors",
        "office:consulting",
    )
    assert classify_osm_tags({"building": "dormitory"}, "cloud_kitchen") == (
        "demand_anchors",
        "building:dormitory",
    )
    assert classify_osm_tags({"amenity": "fuel"}, "cloud_kitchen") == (
        "complementary",
        "amenity:fuel",
    )
    assert set(CATEGORY_PROFILES.keys()) == {
        "cafe_fnb",
        "cloud_kitchen",
        "retail",
        "tech_coworking",
        "health_wellness",
        "quick_commerce",
    }
