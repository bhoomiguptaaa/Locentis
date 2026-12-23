from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.routers import validation as validation_router  # noqa: E402

HEADER = (
    "outlet_id,name,city_slug,lat,lng,business_category,service_mode,status,"
    "opened_year,closed_year,months_open,osm_id,audit_tier,verification_source,notes"
)

VALID_SMALL_CSV = "\n".join(
    [
        HEADER,
        "TST-001,Alpha Cafe,lucknow,26.847900,80.947800,cafe_fnb,walk_in,operating,2021,,36,,field_verified,field-survey,Test operating row",
        "TST-002,Beta Cafe,lucknow,26.845200,80.927800,cafe_fnb,walk_in,closed,2012,2023,132,,field_verified,field-survey,Test closed row",
        "TST-003,Gamma Kitchen,lucknow,26.860000,80.950000,cloud_kitchen,delivery,operating,2020,,48,,field_verified,field-survey,Test delivery row",
        "TST-004,Delta Kitchen,lucknow,26.855000,80.940000,cloud_kitchen,delivery,closed,2018,2022,48,,field_verified,field-survey,Test closed delivery row",
    ]
)

BAD_COORDS_CSV = "\n".join(
    [
        HEADER,
        "TST-001,Outside India,lucknow,48.856600,2.352200,cafe_fnb,walk_in,operating,2021,,36,,field_verified,field-survey,Bad coords",
        "TST-002,Beta Cafe,lucknow,26.845200,80.927800,cafe_fnb,walk_in,closed,2012,2023,132,,field_verified,field-survey,Test closed row",
    ]
)


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide a FastAPI TestClient wired to an isolated temporary SQLite database."""
    test_db = tmp_path / "test_locentis.db"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(test_db))
    validation_router.clear_validation_cache()
    with TestClient(app) as client:
        yield client
    validation_router.clear_validation_cache()


def test_report_endpoint_returns_full_benchmark(isolated_client: TestClient):
    response = isolated_client.get("/api/v1/validation/report?bootstraps=200")
    assert response.status_code == 200
    payload = response.json()

    assert len(payload["models"]) == 5
    model_ids = {m["model_id"] for m in payload["models"]}
    assert "locentis_lvi" in model_ids
    assert len(payload["comparisons_vs_lvi"]) == 4
    assert payload["leakage_audit"]["zero_leakage_enforced"] is True
    assert payload["leakage_audit"]["total_outlets_scored"] == 72
    assert payload["honest_verdict"].strip() != ""
    assert payload["scored_outlets"] == []


def test_evaluate_csv_endpoint_returns_report_and_warnings(isolated_client: TestClient):
    response = isolated_client.post(
        "/api/v1/validation/evaluate-csv",
        json={"csv_content": VALID_SMALL_CSV, "bootstraps": 100, "seed": 42},
    )
    assert response.status_code == 200
    payload = response.json()

    assert payload["dataset_summary"]["total_outlets"] == 4
    assert len(payload["models"]) == 5
    warnings = " ".join(payload["dataset_summary"]["survivorship_warnings"])
    assert "fewer than 50" in warnings
    assert payload["leakage_audit"]["zero_leakage_enforced"] is True
    assert payload["honest_verdict"].strip() != ""


def test_evaluate_csv_rejects_out_of_india_coordinates(isolated_client: TestClient):
    response = isolated_client.post(
        "/api/v1/validation/evaluate-csv",
        json={"csv_content": BAD_COORDS_CSV, "bootstraps": 100, "seed": 42},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "India" in detail["message"]


def test_evaluate_csv_rejects_malformed_csv(isolated_client: TestClient):
    malformed = "outlet_id,name\nTST-001,Only Two Columns\n"
    response = isolated_client.post(
        "/api/v1/validation/evaluate-csv",
        json={"csv_content": malformed, "bootstraps": 100},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "missing required column" in detail["message"].lower()


def test_template_csv_endpoint_serves_csv_with_headers(isolated_client: TestClient):
    response = isolated_client.get("/api/v1/validation/template-csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers.get("content-disposition", "")
    assert "locentis_outlets_template.csv" in response.headers.get(
        "content-disposition", ""
    )
    first_line = response.text.splitlines()[0]
    for column in (
        "outlet_id",
        "name",
        "city_slug",
        "lat",
        "lng",
        "business_category",
        "service_mode",
        "status",
        "verification_source",
    ):
        assert column in first_line
