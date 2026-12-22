from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.services.rate_limiter import reset_ai_rate_limiter  # noqa: E402
from app.services.scoring_service import score_site  # noqa: E402


def _sample_site_analysis(city_name: str = "Bengaluru") -> Dict[str, Any]:
    pois = {
        "competitors": [
            {
                "id": "node/1",
                "name": "Third Wave Coffee",
                "bucket": "competitors",
                "osm_type": "amenity:cafe",
                "lat": 12.9788,
                "lng": 77.6415,
                "distance_m": 120.0,
            }
        ],
        "demand_anchors": [
            {
                "id": "node/2",
                "name": "Indiranagar Metro",
                "bucket": "demand_anchors",
                "osm_type": "railway:station",
                "lat": 12.9783,
                "lng": 77.6386,
                "distance_m": 280.0,
            }
        ],
        "complementary": [
            {
                "id": "node/3",
                "name": "Blossom Books",
                "bucket": "complementary",
                "osm_type": "shop:books",
                "lat": 12.9795,
                "lng": 77.6432,
                "distance_m": 190.0,
            }
        ],
    }
    scoring = score_site(
        lat=12.9784,
        lng=77.6412,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=pois,
        city_name=city_name,
    )
    return {
        "location": {"lat": 12.9784, "lng": 77.6412, "city_name": city_name},
        "radius_m": 1000,
        "business_category": "cafe_fnb",
        "cache_hit": True,
        "data_source": "sqlite-cache",
        "counts": {"competitors": 1, "demand_anchors": 1, "complementary": 1, "total": 3},
        "pois": pois,
        "scoring": scoring.model_dump(),
    }


@pytest.fixture(autouse=True)
def isolated_rate_limit_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Reset AI rate limiter before and after each test and use offline SQLite."""
    reset_ai_rate_limiter()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "rate_limit_test.db"))
    try:
        yield
    finally:
        reset_ai_rate_limiter()


def test_investment_memo_sliding_window_and_429_headers(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_RATE_LIMIT_MAX_REQUESTS", "3")
    monkeypatch.setenv("AI_RATE_LIMIT_WINDOW_SECONDS", "60")

    payload = {"site_analysis": _sample_site_analysis()}

    with TestClient(app) as client:
        for expected_remaining in ("2", "1", "0"):
            resp = client.post("/api/v1/ai/investment-memo", json=payload)
            assert resp.status_code == 200
            assert resp.headers["X-RateLimit-Limit"] == "3"
            assert resp.headers["X-RateLimit-Remaining"] == expected_remaining
            assert int(resp.headers["X-RateLimit-Reset"]) > 0

        blocked = client.post("/api/v1/ai/investment-memo", json=payload)
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) > 0
        assert blocked.headers["X-RateLimit-Limit"] == "3"
        assert blocked.headers["X-RateLimit-Remaining"] == "0"
        assert int(blocked.headers["X-RateLimit-Reset"]) > 0
        assert "AI rate limit exceeded" in blocked.json()["detail"]


def test_ai_chat_shortlist_compare_protected_and_status_unlimited(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AI_RATE_LIMIT_MAX_REQUESTS", "2")
    monkeypatch.setenv("AI_RATE_LIMIT_WINDOW_SECONDS", "60")

    site_a = _sample_site_analysis("Bengaluru")
    site_b = _sample_site_analysis("Lucknow")

    with TestClient(app) as client:
        saved_a = client.post(
            "/api/v1/shortlist",
            json={"label": "Site A", "site_analysis": site_a},
        )
        saved_b = client.post(
            "/api/v1/shortlist",
            json={"label": "Site B", "site_analysis": site_b},
        )
        assert saved_a.status_code == 201
        assert saved_b.status_code == 201
        site_ids = [saved_a.json()["id"], saved_b.json()["id"]]

        # Request 1/2: AI chat
        chat_resp = client.post(
            "/api/v1/ai/chat",
            json={
                "site_analysis": site_a,
                "question": "Which competitor is closest?",
                "history": [],
            },
        )
        assert chat_resp.status_code == 200
        assert chat_resp.headers["X-RateLimit-Remaining"] == "1"

        # Request 2/2: Shortlist compare (shares sliding window)
        compare_resp = client.post(
            "/api/v1/shortlist/compare",
            json={"site_ids": site_ids},
        )
        assert compare_resp.status_code == 200
        assert compare_resp.headers["X-RateLimit-Remaining"] == "0"

        # Request 3: Compare is rate limited (429)
        blocked_compare = client.post(
            "/api/v1/shortlist/compare",
            json={"site_ids": site_ids},
        )
        assert blocked_compare.status_code == 429
        assert int(blocked_compare.headers["Retry-After"]) > 0

        # /api/v1/ai/status remains unlimited
        for _ in range(4):
            status_resp = client.get("/api/v1/ai/status")
            assert status_resp.status_code == 200
            assert "X-RateLimit-Remaining" not in status_resp.headers


def test_separate_forwarded_ips_have_independent_windows(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AI_RATE_LIMIT_MAX_REQUESTS", "2")
    monkeypatch.setenv("AI_RATE_LIMIT_WINDOW_SECONDS", "60")

    payload = {"site_analysis": _sample_site_analysis()}
    ip_a_headers = {"X-Forwarded-For": "198.51.100.10, 10.0.0.1"}
    ip_b_headers = {"X-Forwarded-For": "203.0.113.42"}

    with TestClient(app) as client:
        assert client.post("/api/v1/ai/investment-memo", json=payload, headers=ip_a_headers).status_code == 200
        assert client.post("/api/v1/ai/investment-memo", json=payload, headers=ip_a_headers).status_code == 200
        assert client.post("/api/v1/ai/investment-memo", json=payload, headers=ip_a_headers).status_code == 429

        other_ip = client.post(
            "/api/v1/ai/investment-memo",
            json=payload,
            headers=ip_b_headers,
        )
        assert other_ip.status_code == 200
        assert other_ip.headers["X-RateLimit-Remaining"] == "1"
