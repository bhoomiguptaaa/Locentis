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
from app.services.claim_verifier import (  # noqa: E402
    extract_numeric_tokens,
    verify_claim_batch,
    verify_single_claim,
)
from app.services.geo_retriever import build_fact_ledger  # noqa: E402
from app.services.scoring_service import score_site  # noqa: E402


def _build_hazratganj_site(user_rent_inr_sqft: float = 74.0):
    pois = {
        "competitors": [
            {
                "id": "snapshot/lucknow/node/104",
                "name": "Cherry Tree Cafe Hazratganj",
                "bucket": "competitors",
                "osm_type": "amenity:cafe",
                "lat": 26.8479,
                "lng": 80.9478,
                "distance_m": 207.2,
            },
            {
                "id": "snapshot/lucknow/node/106",
                "name": "Royal Cafe Hazratganj",
                "bucket": "competitors",
                "osm_type": "amenity:restaurant",
                "lat": 26.8484,
                "lng": 80.9458,
                "distance_m": 193.2,
            },
        ],
        "demand_anchors": [
            {
                "id": "snapshot/lucknow/node/101",
                "name": "Hazratganj Metro Station",
                "bucket": "demand_anchors",
                "osm_type": "railway:station",
                "lat": 26.8495,
                "lng": 80.9465,
                "distance_m": 312.8,
            },
            {
                "id": "snapshot/lucknow/node/103",
                "name": "Sahara Ganj Mall",
                "bucket": "demand_anchors",
                "osm_type": "shop:mall",
                "lat": 26.8518,
                "lng": 80.9450,
                "distance_m": 579.5,
            },
        ],
        "complementary": [
            {
                "id": "snapshot/lucknow/node/108",
                "name": "Universal Booksellers",
                "bucket": "complementary",
                "osm_type": "shop:books",
                "lat": 26.8469,
                "lng": 80.9469,
                "distance_m": 72.9,
            }
        ],
    }
    scoring = score_site(
        lat=26.8467,
        lng=80.9462,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=pois,
        city_name="Lucknow",
        user_rent_inr_sqft=user_rent_inr_sqft,
    )
    return {
        "location": {"lat": 26.8467, "lng": 80.9462, "city_name": "Lucknow"},
        "radius_m": 1000,
        "business_category": "cafe_fnb",
        "cache_hit": True,
        "data_source": "postgis-geofabrik",
        "counts": {"competitors": 2, "demand_anchors": 2, "complementary": 1, "total": 5},
        "pois": pois,
        "scoring": scoring.model_dump(),
    }


def test_extract_numeric_tokens_handles_indian_formats_and_ignores_ids():
    text = (
        "Citing F-DIST-COMP-1 and DOC-LKO-ZONING-01: Pin scores 68.8/100. "
        "Catchment covers 2,46,678 residents (19,640/km², +66.7% delta, -14% discount) "
        "at ₹152 (range ₹122–₹190, opex ₹1,15,000), 180m rival, 1.0 km radius, 15-min Tier-2 hub."
    )
    tokens = extract_numeric_tokens(text)
    assert tokens == [
        68.8,
        246678.0,
        19640.0,
        66.7,
        -14.0,
        152.0,
        122.0,
        190.0,
        115000.0,
        180.0,
        1.0,
        15.0,
    ]
    assert 100.0 not in tokens
    assert 1.0 in tokens  # From '1.0 km', NOT from F-DIST-COMP-1 or DOC-LKO-ZONING-01

    roadmap_tokens = extract_numeric_tokens(
        "90-day rollout Days 1–30: Lock lease near ₹74/sq.ft/mo.",
        allow_roadmap_days=True,
    )
    assert roadmap_tokens == [74.0]


def test_verify_single_claim_rules_and_evidence_resolution():
    site = _build_hazratganj_site(user_rent_inr_sqft=74.0)
    ledger = build_fact_ledger(site)
    fact_map = {fact.fact_id: fact for fact in ledger.facts}

    # Rule 1: empty & missing citation
    v_empty, r_empty = verify_single_claim("   ", ["F-SCORE-LVI"], fact_map, "test", "C1")
    assert v_empty is None and r_empty is not None and r_empty.reason == "rejected_empty"

    v_uncited, r_uncited = verify_single_claim(
        "Rent is ₹74/sq.ft/mo.", [], fact_map, "test", "C2"
    )
    assert v_uncited is None and r_uncited is not None and r_uncited.reason == "rejected_missing_citation"

    # Rule 2: unknown fact_id
    v_unk, r_unk = verify_single_claim(
        "Score is high.", ["F-FAKE-99"], fact_map, "test", "C3"
    )
    assert v_unk is None and r_unk is not None and r_unk.reason == "rejected_unknown_fact_id"

    # Rule 3: ungrounded numbers (distance 450m instead of 193m, or rent ₹999)
    v_dist, r_dist = verify_single_claim(
        "Nearest rival sits 450m away.", ["F-DIST-COMP-1"], fact_map, "test", "C4"
    )
    assert v_dist is None and r_dist is not None
    assert r_dist.reason == "rejected_ungrounded_number"
    assert r_dist.unmatched_numbers == [450.0]

    v_rent, r_rent = verify_single_claim(
        "Commercial rent is ₹999/sq.ft/mo.", ["F-RENT-EST"], fact_map, "test", "C5"
    )
    assert v_rent is None and r_rent is not None
    assert r_rent.reason == "rejected_ungrounded_number"
    assert r_rent.unmatched_numbers == [999.0]

    # Signed delta equivalence: negative delta_pct authorizes positive magnitude in prose ('X% below')
    quoted_fact = fact_map["F-RENT-QUOTED"]
    abs_delta = abs(float(quoted_fact.values["delta_vs_estimate_pct"]))
    v_delta, r_delta = verify_single_claim(
        f"Quoted rent of ₹74/sq.ft/mo is {abs_delta}% below model benchmark ₹{quoted_fact.values['benchmark_mid_inr_sqft']}/sq.ft/mo.",
        ["F-RENT-QUOTED"],
        fact_map,
        "rent",
        "C6",
    )
    assert r_delta is None and v_delta is not None and v_delta.verified is True

    # Valid POI claim attaches exact POI EvidenceAnchor coordinates & ID
    v_poi, r_poi = verify_single_claim(
        "Hazratganj Metro Station sits 313m away from the pin.",
        ["F-DIST-ANCHOR-1"],
        fact_map,
        "anchors",
        "C7",
    )
    assert r_poi is None and v_poi is not None
    assert len(v_poi.evidence) == 1
    assert v_poi.evidence[0].target_type == "poi"
    assert v_poi.evidence[0].poi_ids == ["snapshot/lucknow/node/101"]
    assert v_poi.evidence[0].lat == 26.8495

    # Batch audit computes unsupported_claim_rate_pct cleanly across valid + rejected claims
    batch_ver, batch_rej, batch_audit = verify_claim_batch(
        [
            {
                "section": "anchors",
                "text": "Hazratganj Metro Station sits 313m away.",
                "fact_ids": ["F-DIST-ANCHOR-1"],
            },
            {
                "section": "rent",
                "text": "Commercial rent is ₹999/sq.ft/mo.",
                "fact_ids": ["F-RENT-EST"],
            },
        ],
        fact_map,
    )
    assert len(batch_ver) == 1
    assert len(batch_rej) == 1
    assert batch_audit.unsupported_claim_rate_pct == 50.0


def test_mocked_gemini_strips_hallucinated_claims_and_logs_audit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "claim_verifier_test.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-4-hydrogen")

    site = _build_hazratganj_site(user_rent_inr_sqft=74.0)
    lvi_score = site["scoring"]["viability_score"]
    nearest_dist = 193

    # 1 valid executive_verdict claim + 1 hallucinated risk claim (450m) + 1 valid risk claim + missing citation strength
    memo_payload = {
        "executive_verdict_claims": [
            {
                "text": f"Target Lucknow pin scores {lvi_score}/100 with user-quoted rent ₹74/sq.ft/mo.",
                "fact_ids": ["F-SCORE-LVI", "F-RENT-QUOTED"],
            }
        ],
        "micro_location_thesis_claims": [
            {
                "text": "Hazratganj Metro Station sits 313m away near the pin.",
                "fact_ids": ["F-DIST-ANCHOR-1"],
            }
        ],
        "strengths": [
            {
                "text": "Universal Booksellers sits 73m away for cross-footfall.",
                "fact_ids": ["F-DIST-SYNERGY-1"],
            }
        ],
        "risks": [
            {
                "text": "Hallucinated rival sits 950m away charging ₹999/sq.ft/mo.",
                "fact_ids": ["F-DIST-COMP-1"],
            },
            {
                "text": f"Royal Cafe Hazratganj competes {nearest_dist}m away.",
                "fact_ids": ["F-DIST-COMP-1"],
            },
        ],
        "mitigation_strategies": [
            {
                "text": "Align signage with DOC-LKO-ZONING-01 heritage facade norms.",
                "fact_ids": ["DOC-LKO-ZONING-01"],
            }
        ],
    }

    chat_payload = {
        "claims": [
            {
                "text": f"Nearest competitor Royal Cafe Hazratganj sits {nearest_dist}m away.",
                "fact_ids": ["F-DIST-COMP-1"],
            },
            {
                "text": "Daily pedestrian CCTV traffic is exactly 8,400 people.",
                "fact_ids": ["F-SCORE-LVI"],
            },
        ]
    }

    def fake_transport(request: httpx.Request) -> httpx.Response:
        body_text = request.content.decode("utf-8")
        if "Retrieved Fact Ledger" in body_text and "executive_verdict_claims" in body_text:
            text = json.dumps(memo_payload)
        else:
            text = json.dumps(chat_payload)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": text}]}}]},
        )

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_analyst_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(fake_transport), **kw),
    )

    with TestClient(app) as client:
        memo_resp = client.post("/api/v1/ai/investment-memo", json={"site_analysis": site})
        assert memo_resp.status_code == 200
        memo = memo_resp.json()
        assert memo["source"] == "live-gemini"
        assert "950m" not in json.dumps(memo["risks"])
        assert "₹999" not in json.dumps(memo["risks"])
        assert len(memo["risks"]) == 1
        assert f"{nearest_dist}m" in memo["risks"][0]
        assert memo["grounding_audit"]["rejected_claims_count"] == 1
        assert memo["grounding_audit"]["rejected_claims"][0]["reason"] == "rejected_ungrounded_number"
        assert 950.0 in memo["grounding_audit"]["rejected_claims"][0]["unmatched_numbers"]
        assert all(len(c["evidence"]) >= 1 for c in memo["verified_claims"])

        chat_resp = client.post(
            "/api/v1/ai/chat",
            json={
                "site_analysis": site,
                "question": "How close is the nearest competitor and what is CCTV traffic?",
                "history": [],
            },
        )
        assert chat_resp.status_code == 200
        chat = chat_resp.json()
        assert chat["source"] == "live-gemini"
        assert "8,400" not in chat["reply"]
        assert "Royal Cafe Hazratganj" in chat["reply"]
        assert chat["citations"] == ["F-DIST-COMP-1"]
        assert chat["grounding_audit"]["rejected_claims_count"] == 1
        assert chat["grounding_audit"]["unsupported_claim_rate_pct"] == 50.0
        assert chat["verified_claims"][0]["evidence"][0]["target_type"] == "poi"
        assert chat["verified_claims"][0]["evidence"][0]["poi_ids"] == ["snapshot/lucknow/node/106"]
