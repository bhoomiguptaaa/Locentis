from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.models.report_schemas import SitePdfReportRequest  # noqa: E402
from app.models.schemas import SavedSiteDetail, SiteAnalyzeResponse, UnitEconomicsRequest  # noqa: E402
from app.services.economics_service import simulate_unit_economics  # noqa: E402
from app.services.pdf_report_service import (  # noqa: E402
    ODBL_FOOTER_TEXT,
    generate_project_pdf,
    generate_site_pdf,
    sanitize_pdf_text,
)
from app.services.rate_limiter import reset_ai_rate_limiter  # noqa: E402
from app.services.scoring_service import score_site  # noqa: E402


def _build_site_analysis(
    city_name: str = "Lucknow",
    lat: float = 26.8467,
    lng: float = 80.9462,
    user_rent_inr_sqft: float | None = None,
) -> SiteAnalyzeResponse:
    pois = {
        "competitors": [
            {
                "id": "snapshot/lucknow/node/106",
                "name": "Royal Cafe Hazratganj",
                "bucket": "competitors",
                "osm_type": "amenity:restaurant",
                "lat": lat + 0.0017,
                "lng": lng - 0.0004,
                "distance_m": 193.2,
            }
        ],
        "demand_anchors": [
            {
                "id": "snapshot/lucknow/node/101",
                "name": "Hazratganj Metro Station",
                "bucket": "demand_anchors",
                "osm_type": "railway:station",
                "lat": lat + 0.0028,
                "lng": lng + 0.0003,
                "distance_m": 312.8,
            }
        ],
        "complementary": [
            {
                "id": "snapshot/lucknow/node/108",
                "name": "Universal Booksellers",
                "bucket": "complementary",
                "osm_type": "shop:books",
                "lat": lat + 0.0002,
                "lng": lng + 0.0007,
                "distance_m": 72.9,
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
        user_rent_inr_sqft=user_rent_inr_sqft,
    )
    return SiteAnalyzeResponse(
        location={"lat": lat, "lng": lng, "city_name": city_name},
        radius_m=1000,
        business_category="cafe_fnb",
        cache_hit=False,
        data_source="postgis-geofabrik",
        counts={"competitors": 1, "demand_anchors": 1, "complementary": 1, "total": 3},
        pois=pois,
        scoring=scoring,
    )


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET", "pdf-test-jwt-secret")
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "pdf_reports_test.db"))
    reset_ai_rate_limiter()
    with TestClient(app) as test_client:
        yield test_client
    reset_ai_rate_limiter()


def test_sanitize_pdf_text_handles_currency_unicode_and_xml():
    raw = "Rent ₹85–₹110/ft² • “Prime & Corner” <Tag> — Lucknow"
    cleaned = sanitize_pdf_text(raw)
    assert "₹" not in cleaned
    assert "•" not in cleaned
    assert "—" not in cleaned
    assert "–" not in cleaned
    assert "²" not in cleaned
    assert "Rs. 85-Rs. 110/ft2" in cleaned
    assert '"Prime &amp; Corner" &lt;Tag&gt; - Lucknow' in cleaned


def test_generate_site_pdf_uncompressed_content_both_rent_sources():
    # 1. Model Estimate path
    site_est = _build_site_analysis(user_rent_inr_sqft=None)
    pdf_est = generate_site_pdf(
        SitePdfReportRequest(
            site_analysis=site_est,
            label="Hazratganj Corner Est",
            project_name="Lucknow Expansion Q1",
        ),
        page_compression=0,
    )
    assert pdf_est.startswith(b"%PDF-")
    assert len(pdf_est) > 2000

    text_est = pdf_est.decode("latin-1", errors="ignore")
    assert "LOCENTIS - SITE VIABILITY & UNIT ECONOMICS BRIEF" in text_est
    assert "Hazratganj Corner Est" in text_est
    assert "Lucknow Expansion Q1" in text_est
    assert "[Model Estimate]" in text_est
    assert "Rs." in text_est
    assert "OpenStreetMap" in text_est
    assert "ODbL" in text_est
    assert "WorldPop" in text_est
    assert "Hazratganj Metro Station" in text_est
    assert "Royal Cafe Hazratganj" in text_est
    assert "DOC-LKO-" in text_est or "DOC-IND-" in text_est
    assert "F-SCORE-LVI" in text_est

    # 2. User Quoted rent override path
    site_quoted = _build_site_analysis(user_rent_inr_sqft=95.0)
    pdf_quoted = generate_site_pdf(
        SitePdfReportRequest(
            site_analysis=site_quoted,
            label="Hazratganj Landlord Quote",
        ),
        page_compression=0,
    )
    text_quoted = pdf_quoted.decode("latin-1", errors="ignore")
    assert "[User Quoted]" in text_quoted
    assert "Rs. 95/sq.ft/mo" in text_quoted


def test_generate_project_pdf_uncompressed_content():
    site_1 = _build_site_analysis("Lucknow", 26.8467, 80.9462, user_rent_inr_sqft=78.0)
    site_2 = _build_site_analysis("Jaipur", 26.9124, 75.7873, user_rent_inr_sqft=None)
    econ_1 = simulate_unit_economics(
        UnitEconomicsRequest(business_category="cafe_fnb", rent_per_sqft_inr=78.0)
    )
    econ_2 = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category="cafe_fnb",
            rent_per_sqft_inr=float(site_2.scoring.estimated_rent_inr_sqft.mid),
        )
    )

    saved = [
        SavedSiteDetail(
            id="s1",
            label="Hazratganj Main Road",
            city_name="Lucknow",
            lat=26.8467,
            lng=80.9462,
            radius_m=1000,
            business_category="cafe_fnb",
            viability_score=site_1.scoring.viability_score,
            grade=site_1.scoring.grade,
            estimated_rent_mid=78.0,
            break_even_orders_day=econ_1.break_even_orders_per_day,
            payback_months=econ_1.scenarios["base"].payback_months,
            notes="Corner unit with terrace seating",
            created_at="2026-12-29T00:00:00+00:00",
            site_analysis=site_1,
            unit_economics=econ_1,
        ),
        SavedSiteDetail(
            id="s2",
            label="MI Road Heritage Row",
            city_name="Jaipur",
            lat=26.9124,
            lng=75.7873,
            radius_m=1000,
            business_category="cafe_fnb",
            viability_score=site_2.scoring.viability_score,
            grade=site_2.scoring.grade,
            estimated_rent_mid=float(site_2.scoring.estimated_rent_inr_sqft.mid),
            break_even_orders_day=econ_2.break_even_orders_per_day,
            payback_months=econ_2.scenarios["base"].payback_months,
            notes="",
            created_at="2026-12-29T00:00:00+00:00",
            site_analysis=site_2,
            unit_economics=econ_2,
        ),
    ]

    pdf_bytes = generate_project_pdf(
        title="North India Cafe Launch",
        sites=saved,
        page_compression=0,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 2500

    text = pdf_bytes.decode("latin-1", errors="ignore")
    assert "LOCENTIS PROJECT SHORTLIST - North India Cafe Launch" in text
    assert "Hazratganj Main Road" in text
    assert "MI Road Heritage Row" in text
    assert "Corner unit with terrace seating" in text
    assert "ODbL" in text
    assert "OpenStreetMap contributors" in text
    assert "openstreetmap.org/copyright" in text
    assert "Locentis Geospatial Intelligence" in text


def test_reports_endpoints_guest_authenticated_and_isolation(client: TestClient):
    site_payload = _build_site_analysis("Lucknow", 26.8467, 80.9462, 85.0).model_dump()

    # 1. Single-site PDF works for guest users without auth
    site_res = client.post(
        "/api/v1/reports/site-pdf",
        json={"site_analysis": site_payload, "label": "Hazratganj / Block A!"},
    )
    assert site_res.status_code == 200
    assert site_res.headers["content-type"] == "application/pdf"
    assert "locentis_site_brief_hazratganj_block_a.pdf" in site_res.headers["content-disposition"]
    assert site_res.content.startswith(b"%PDF-")

    # 2. Empty guest project-pdf returns 400
    empty_res = client.post("/api/v1/reports/project-pdf", json={})
    assert empty_res.status_code == 400

    # Guest passing project_id is rejected with 401
    unauth_proj_res = client.post(
        "/api/v1/reports/project-pdf",
        json={"project_id": "some-project-id"},
    )
    assert unauth_proj_res.status_code == 401

    # 3. Register User A & User B and verify project-pdf tenant isolation
    user_a = client.post(
        "/api/v1/auth/register",
        json={"name": "User A", "email": "pdfa@example.com", "password": "Password123!"},
    ).json()
    user_b = client.post(
        "/api/v1/auth/register",
        json={"name": "User B", "email": "pdfb@example.com", "password": "Password123!"},
    ).json()
    headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    proj_a = client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"name": "Lucknow Cafe Flagship"},
    ).json()
    proj_a_id = proj_a["id"]

    saved_a = client.post(
        "/api/v1/shortlist",
        headers=headers_a,
        json={
            "label": "User A Site 1",
            "project_id": proj_a_id,
            "site_analysis": site_payload,
        },
    )
    assert saved_a.status_code == 201
    site_a_id = saved_a.json()["id"]

    # User A can download their project PDF cleanly
    proj_pdf_res = client.post(
        "/api/v1/reports/project-pdf",
        headers=headers_a,
        json={"project_id": proj_a_id},
    )
    assert proj_pdf_res.status_code == 200
    assert proj_pdf_res.headers["content-type"] == "application/pdf"
    assert (
        "locentis_project_report_lucknow_cafe_flagship.pdf"
        in proj_pdf_res.headers["content-disposition"]
    )
    assert proj_pdf_res.content.startswith(b"%PDF-")

    # User B cannot export User A's project_id (404) or User A's site_id (400)
    assert (
        client.post(
            "/api/v1/reports/project-pdf",
            headers=headers_b,
            json={"project_id": proj_a_id},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/reports/project-pdf",
            headers=headers_b,
            json={"site_ids": [site_a_id]},
        ).status_code
        == 400
    )
