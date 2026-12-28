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


def _build_sample_site_analysis():
    pois = {
        "competitors": [
            {
                "id": "node/101",
                "name": "Third Wave Coffee",
                "bucket": "competitors",
                "osm_type": "amenity:cafe",
                "lat": 12.9788,
                "lng": 77.6415,
                "distance_m": 120.0,
            },
            {
                "id": "node/102",
                "name": "Blue Tokai Roasters",
                "bucket": "competitors",
                "osm_type": "amenity:cafe",
                "lat": 12.9801,
                "lng": 77.6425,
                "distance_m": 410.0,
            },
        ],
        "demand_anchors": [
            {
                "id": "node/201",
                "name": "Indiranagar Metro Station",
                "bucket": "demand_anchors",
                "osm_type": "railway:station",
                "lat": 12.9783,
                "lng": 77.6386,
                "distance_m": 280.0,
            },
            {
                "id": "way/202",
                "name": "CMH Road Commercial Hub",
                "bucket": "demand_anchors",
                "osm_type": "landuse:commercial",
                "lat": 12.9795,
                "lng": 77.6395,
                "distance_m": 340.0,
            },
        ],
        "complementary": [
            {
                "id": "way/301",
                "name": "Atta Galatta Bookstore",
                "bucket": "complementary",
                "osm_type": "shop:books",
                "lat": 12.9790,
                "lng": 77.6400,
                "distance_m": 210.0,
            },
        ],
    }

    scoring = score_site(
        lat=12.9784,
        lng=77.6412,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=pois,
        city_name="Bengaluru",
    )

    return {
        "location": {"lat": 12.9784, "lng": 77.6412, "city_name": "Bengaluru"},
        "radius_m": 1000,
        "business_category": "cafe_fnb",
        "cache_hit": False,
        "data_source": "openstreetmap-overpass",
        "counts": {
            "competitors": 2,
            "demand_anchors": 2,
            "complementary": 1,
            "total": 5,
        },
        "pois": pois,
        "scoring": scoring.model_dump(),
    }


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "ai_test.db"))
    with TestClient(app) as test_client:
        yield test_client


def test_ai_status_absent_vs_present(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-4-hydrogen")

    absent_resp = client.get("/api/v1/ai/status")
    assert absent_resp.status_code == 200
    assert absent_resp.json() == {
        "configured": False,
        "model": "gemini-4-hydrogen",
    }

    secret = "test-secret-gemini-key"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    present_resp = client.get("/api/v1/ai/status")
    assert present_resp.status_code == 200
    assert present_resp.json() == {
        "configured": True,
        "model": "gemini-4-hydrogen",
    }
    assert secret not in present_resp.text


def test_investment_memo_deterministic_fallback_cites_real_pois_and_lvi(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    site_analysis = _build_sample_site_analysis()

    resp = client.post(
        "/api/v1/ai/investment-memo",
        json={"site_analysis": site_analysis},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "deterministic-analyst"
    assert str(site_analysis["scoring"]["viability_score"]) in body["executive_verdict"]
    assert "Indiranagar Metro Station" in body["micro_location_thesis"]
    assert "Third Wave Coffee" in body["micro_location_thesis"]
    assert len(body["recommended_concepts"]) == 3
    assert len(body["launch_roadmap_90d"]) == 3


def test_investment_memo_live_gemini_with_model_fallback(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-live-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-4-hydrogen")
    site_analysis = _build_sample_site_analysis()

    seen_models = []
    gemini_json = {
        "executive_verdict_claims": [
            {
                "text": "Bengaluru Indiranagar scores LVI 49.76/100 (Grade C) with ₹133/sq.ft/mo model rent estimate.",
                "fact_ids": ["F-SCORE-LVI", "F-RENT-EST"],
            }
        ],
        "micro_location_thesis_claims": [
            {
                "text": "Indiranagar Metro Station (280m) anchors walk-in volume across the NW quadrant (66.0/100).",
                "fact_ids": ["F-DIST-ANCHOR-1", "F-QUAD-BEST"],
            }
        ],
        "strengths": [
            {
                "text": "280m proximity to Indiranagar Metro Station drives transit footfall.",
                "fact_ids": ["F-DIST-ANCHOR-1"],
            }
        ],
        "risks": [
            {
                "text": "Third Wave Coffee sits 120m away near the pin.",
                "fact_ids": ["F-DIST-COMP-1"],
            }
        ],
        "mitigation_strategies": [
            {
                "text": "Focus storefront visibility toward the NW quadrant (1 anchor, 0 competitors).",
                "fact_ids": ["F-QUAD-BEST"],
            }
        ],
        "recommended_concepts": [
            {
                "title": "Roastery Express",
                "target_audience": "Metro commuters",
                "positioning_why": "Captures NW metro demand gap",
            }
        ],
        "launch_roadmap_90d": [
            {
                "phase": "Days 1-30",
                "focus": "Site audit",
                "actions": ["Audit metro peak hours"],
            }
        ],
    }

    def fake_transport(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "gemini-4-hydrogen" in url:
            seen_models.append("gemini-4-hydrogen")
            return httpx.Response(404, json={"error": {"message": "Model not found"}})
        seen_models.append("gemini-3.5-flash-lite")
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(gemini_json)}]}}
                ]
            },
        )

    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ai_analyst_service.httpx, "AsyncClient", mock_client_factory)

    resp = client.post(
        "/api/v1/ai/investment-memo",
        json={"site_analysis": site_analysis},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert seen_models == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    assert body["source"] == "live-gemini"
    assert body["model"] == "gemini-3.5-flash-lite"
    assert body["executive_verdict"] == gemini_json["executive_verdict_claims"][0]["text"]
    assert body["grounding_audit"]["rejected_claims_count"] == 0
    assert len(body["verified_claims"]) == 5


def test_chat_deterministic_and_live_gemini_modes(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    site_analysis = _build_sample_site_analysis()

    # Deterministic fallback test (key absent)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    comp_chat = client.post(
        "/api/v1/ai/chat",
        json={
            "site_analysis": site_analysis,
            "question": "Which nearby competitors pose the biggest threat?",
            "history": [],
        },
    )
    assert comp_chat.status_code == 200
    comp_body = comp_chat.json()
    assert comp_body["source"] == "deterministic-analyst"
    assert "Third Wave Coffee" in comp_body["reply"]
    assert "120m" in comp_body["reply"]
    assert len(comp_body["citations"]) >= 1

    # Mocked live Gemini test
    monkeypatch.setenv("GEMINI_API_KEY", "fake-live-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-4-hydrogen")

    def fake_chat_transport(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        assert len(payload["contents"]) == 3  # 2 history turns + current question
        chat_claims = {
            "claims": [
                {
                    "text": "Indiranagar Metro Station at 280m supports footfall alongside the ₹133/sq.ft/mo model rent estimate.",
                    "fact_ids": ["F-DIST-ANCHOR-1", "F-RENT-EST"],
                }
            ]
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(chat_claims)
                                }
                            ]
                        }
                    }
                ]
            },
        )

    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_chat_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ai_analyst_service.httpx, "AsyncClient", mock_client_factory)

    live_chat = client.post(
        "/api/v1/ai/chat",
        json={
            "site_analysis": site_analysis,
            "question": "Is the estimated rent justified by footfall?",
            "history": [
                {"role": "user", "content": "Overview?"},
                {"role": "assistant", "content": "Solid metro catchment."},
            ],
        },
    )
    assert live_chat.status_code == 200
    live_body = live_chat.json()
    assert live_body["source"] == "live-gemini"
    assert live_body["model"] == "gemini-4-hydrogen"
    assert "F-DIST-ANCHOR-1" in live_body["citations"]
    assert "F-RENT-EST" in live_body["citations"]
    assert live_body["grounding_audit"]["rejected_claims_count"] == 0
    assert len(live_body["verified_claims"]) == 1
