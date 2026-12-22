from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.services import ai_analyst_service  # noqa: E402
from app.services.scoring_service import score_site  # noqa: E402


def _build_site_analysis(
    city_name: str,
    lat: float,
    lng: float,
    competitors_count: int,
    anchors_count: int,
):
    competitors = [
        {
            "id": f"node/c{i}",
            "name": f"{city_name} Rival {i}",
            "bucket": "competitors",
            "osm_type": "amenity:cafe",
            "lat": lat + 0.002 + i * 0.0005,
            "lng": lng + 0.002,
            "distance_m": 260.0 + i * 80.0,
        }
        for i in range(competitors_count)
    ]
    anchors = [
        {
            "id": f"node/a{i}",
            "name": f"{city_name} Anchor {i}",
            "bucket": "demand_anchors",
            "osm_type": "railway:station" if i == 0 else "shop:mall",
            "lat": lat + 0.001 + i * 0.0004,
            "lng": lng - 0.001,
            "distance_m": 180.0 + i * 90.0,
        }
        for i in range(anchors_count)
    ]
    pois = {
        "competitors": competitors,
        "demand_anchors": anchors,
        "complementary": [
            {
                "id": "node/s1",
                "name": f"{city_name} Bookstore",
                "bucket": "complementary",
                "osm_type": "shop:books",
                "lat": lat - 0.001,
                "lng": lng + 0.001,
                "distance_m": 210.0,
            }
        ],
    }

    scoring = score_site(
        lat=lat,
        lng=lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=pois,
        city_name=city_name,
    )
    return {
        "location": {"lat": lat, "lng": lng, "city_name": city_name},
        "radius_m": 1000,
        "business_category": "cafe_fnb",
        "cache_hit": False,
        "data_source": "openstreetmap-overpass",
        "counts": {
            "competitors": len(competitors),
            "demand_anchors": len(anchors),
            "complementary": 1,
            "total": len(competitors) + len(anchors) + 1,
        },
        "pois": pois,
        "scoring": scoring.model_dump(),
    }


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "shortlist_test.db"))
    with TestClient(app) as test_client:
        yield test_client


def test_shortlist_save_auto_economics_list_and_delete(client: TestClient):
    site_a = _build_site_analysis("Bengaluru", 12.9716, 77.5946, competitors_count=2, anchors_count=5)
    site_b = _build_site_analysis("Pune", 18.5204, 73.8567, competitors_count=1, anchors_count=3)

    resp_a = client.post(
        "/api/v1/shortlist",
        json={"label": "Bengaluru Indiranagar", "notes": "Prime corner", "site_analysis": site_a},
    )
    assert resp_a.status_code == 201
    saved_a = resp_a.json()
    assert saved_a["label"] == "Bengaluru Indiranagar"
    assert saved_a["unit_economics"]["break_even_orders_per_day"] > 0

    resp_b = client.post(
        "/api/v1/shortlist",
        json={"label": "Pune Koregaon Park", "site_analysis": site_b},
    )
    assert resp_b.status_code == 201
    saved_b = resp_b.json()

    list_resp = client.get("/api/v1/shortlist")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 2
    # Ordered newest-first
    assert items[0]["id"] == saved_b["id"]
    assert items[1]["id"] == saved_a["id"]

    del_resp = client.delete(f"/api/v1/shortlist/{saved_a['id']}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"deleted": True, "id": saved_a["id"]}

    missing_del = client.delete(f"/api/v1/shortlist/{saved_a['id']}")
    assert missing_del.status_code == 404


def test_compare_validation_rejects_invalid_counts_and_missing_ids(client: TestClient):
    site_a = _build_site_analysis("Bengaluru", 12.9716, 77.5946, competitors_count=2, anchors_count=4)
    saved_a = client.post(
        "/api/v1/shortlist",
        json={"label": "Site A", "site_analysis": site_a},
    ).json()

    # Fewer than 2 -> 422
    too_few = client.post(
        "/api/v1/shortlist/compare",
        json={"site_ids": [saved_a["id"]]},
    )
    assert too_few.status_code == 422

    # More than 3 -> 422
    too_many = client.post(
        "/api/v1/shortlist/compare",
        json={"site_ids": ["1", "2", "3", "4"]},
    )
    assert too_many.status_code == 422

    # Duplicate IDs -> 422
    dup = client.post(
        "/api/v1/shortlist/compare",
        json={"site_ids": [saved_a["id"], saved_a["id"]]},
    )
    assert dup.status_code == 422

    # Non-existent ID -> 404
    missing = client.post(
        "/api/v1/shortlist/compare",
        json={"site_ids": [saved_a["id"], "non-existent-uuid"]},
    )
    assert missing.status_code == 404


def test_compare_two_sites_deterministic_and_live_gemini(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    site_blr = _build_site_analysis("Bengaluru", 12.9716, 77.5946, competitors_count=3, anchors_count=6)
    site_jpr = _build_site_analysis("Jaipur", 26.9124, 75.7873, competitors_count=0, anchors_count=2)

    saved_blr = client.post(
        "/api/v1/shortlist",
        json={"label": "BLR Indiranagar", "site_analysis": site_blr},
    ).json()
    saved_jpr = client.post(
        "/api/v1/shortlist",
        json={"label": "JPR C-Scheme", "site_analysis": site_jpr},
    ).json()

    # Deterministic mode
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    det_resp = client.post(
        "/api/v1/shortlist/compare",
        json={"site_ids": [saved_blr["id"], saved_jpr["id"]]},
    )
    assert det_resp.status_code == 200
    det_body = det_resp.json()
    assert len(det_body["sites"]) == 2
    assert det_body["metric_winners"]["lowest_rent_id"] == saved_jpr["id"]
    assert det_body["metric_winners"]["lowest_competition_pressure_id"] == saved_jpr["id"]
    assert det_body["metric_winners"]["strongest_demand_id"] == saved_blr["id"]
    assert det_body["ai_verdict"]["source"] == "deterministic-analyst"
    assert det_body["ai_verdict"]["recommended_site_id"] in {saved_blr["id"], saved_jpr["id"]}
    assert len(det_body["ai_verdict"]["site_tradeoffs"]) == 2

    # Mocked live Gemini mode
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-4-hydrogen")

    gemini_payload = {
        "recommended_site_id": saved_blr["id"],
        "headline": "BLR Indiranagar wins on demand volume despite higher rent.",
        "comparison_summary": "BLR Indiranagar leads with 6 demand anchors vs 2 in Jaipur C-Scheme.",
        "site_tradeoffs": [
            {
                "site_id": saved_blr["id"],
                "label": "BLR Indiranagar",
                "best_for": "High footfall velocity",
                "key_risk": "Higher lease base",
            },
            {
                "site_id": saved_jpr["id"],
                "label": "JPR C-Scheme",
                "best_for": "Low rent entry",
                "key_risk": "Lower anchor count",
            },
        ],
        "decision_criteria": ["Demand anchor density", "INR payback timeline"],
    }

    def fake_transport(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(gemini_payload)}]}}
                ]
            },
        )

    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ai_analyst_service.httpx, "AsyncClient", mock_client_factory)

    live_resp = client.post(
        "/api/v1/shortlist/compare",
        json={"site_ids": [saved_blr["id"], saved_jpr["id"]]},
    )
    assert live_resp.status_code == 200
    live_body = live_resp.json()
    assert live_body["ai_verdict"]["source"] == "live-gemini"
    assert live_body["ai_verdict"]["recommended_site_id"] == saved_blr["id"]
    assert live_body["ai_verdict"]["headline"] == gemini_payload["headline"]
