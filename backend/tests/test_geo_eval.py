from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.routers import geo_semantic as geo_semantic_router  # noqa: E402
from app.services import geo_eval_service  # noqa: E402
from app.services.geo_eval_service import (  # noqa: E402
    DEFAULT_EVAL_QUESTIONS_PATH,
    load_eval_questions,
    run_geo_semantic_eval,
)
from scripts import run_geo_eval  # noqa: E402


def test_fixed_eval_dataset_shape_and_coverage():
    specs = load_eval_questions(DEFAULT_EVAL_QUESTIONS_PATH)
    assert len(specs) == 30
    grounded = [s for s in specs if not s.is_adversarial]
    adversarial = [s for s in specs if s.is_adversarial]
    assert len(grounded) == 24
    assert len(adversarial) == 6
    assert {s.city_slug for s in specs} == {"lucknow", "jaipur"}
    assert {s.service_mode for s in specs} == {"walk_in", "delivery"}
    assert len({s.question_id for s in specs}) == 30


def test_run_geo_semantic_eval_zero_hallucinations_and_100pct_synthetic_reject():
    report_one = run_geo_semantic_eval()
    report_two = run_geo_semantic_eval()

    assert report_one.total_questions == 30
    assert report_one.unsupported_claim_rate_pct == 0.0
    assert report_one.synthetic_hallucination_rejection_rate_pct == 100.0
    assert report_one.expected_fact_recall_pct >= 90.0
    assert report_one.adversarial_pass_rate_pct == 100.0
    assert report_one.pass_rate_pct >= 95.0
    assert all(r.escaped_unsupported_numbers == 0 for r in report_one.results)

    # Reproducibility check
    assert report_one.model_dump() == report_two.model_dump()


def test_run_geo_eval_cli_writes_json_and_markdown(tmp_path: Path):
    json_out = tmp_path / "eval_report.json"
    md_out = tmp_path / "eval_report.md"

    exit_code = run_geo_eval.main(
        ["--json-out", str(json_out), "--markdown-out", str(md_out)]
    )
    assert exit_code == 0
    assert json_out.exists()
    assert md_out.exists()

    parsed = json.loads(json_out.read_text(encoding="utf-8"))
    assert parsed["total_questions"] == 30
    assert parsed["unsupported_claim_rate_pct"] == 0.0
    assert parsed["synthetic_hallucination_rejection_rate_pct"] == 100.0

    md_text = md_out.read_text(encoding="utf-8")
    assert "Locentis Geo-Semantic RAG Evaluation Report" in md_text
    assert "adversarial" in md_text
    assert "zoning_doc" in md_text


def test_geo_eval_report_endpoint_returns_cached_report(monkeypatch):
    geo_semantic_router.reset_geo_eval_report_cache()
    calls = {"count": 0}
    real_runner = geo_eval_service.run_geo_semantic_eval

    def counting_runner():
        calls["count"] += 1
        return real_runner()

    monkeypatch.setattr(geo_eval_service, "run_geo_semantic_eval", counting_runner)

    try:
        with TestClient(app) as client:
            first = client.get("/api/v1/geo/eval-report")
            second = client.get("/api/v1/geo/eval-report")

        assert first.status_code == 200
        assert second.status_code == 200
        assert calls["count"] == 1
        body = first.json()
        assert body["total_questions"] == 30
        assert body["unsupported_claim_rate_pct"] == 0.0
        assert body["synthetic_hallucination_rejection_rate_pct"] == 100.0
        assert body == second.json()
    finally:
        geo_semantic_router.reset_geo_eval_report_cache()
