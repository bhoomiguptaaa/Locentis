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
from app.services.scoring_service import score_site  # noqa: E402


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
