from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.validation_loader import DEFAULT_OUTLETS_CSV  # noqa: E402
from app.services.validation_metrics import (  # noqa: E402
    compute_bottom_k_closure_rate,
    compute_pr_auc,
    compute_roc_auc,
    compute_separation_stats,
    compute_top_k_precision,
    paired_bootstrap_auc_delta,
)
from app.services.validation_service import run_validation_benchmark  # noqa: E402
from scripts import run_validation  # noqa: E402


def test_roc_auc_exact_values_including_ties():
    assert compute_roc_auc([1, 1, 0, 0], [0.9, 0.8, 0.2, 0.1]) == pytest.approx(1.0)
    assert compute_roc_auc([1, 1, 0, 0], [0.1, 0.2, 0.8, 0.9]) == pytest.approx(0.0)
    assert compute_roc_auc([1, 1, 0, 0], [0.5, 0.5, 0.5, 0.5]) == pytest.approx(0.5)

    # Hand-verified partial ties:
    # pos scores [0.8, 0.4] vs neg scores [0.8, 0.2] -> 0.5 + 1.0 + 0.0 + 1.0 = 2.5 / 4
    assert compute_roc_auc([1, 0, 1, 0], [0.8, 0.8, 0.4, 0.2]) == pytest.approx(0.625)

    assert compute_roc_auc([1, 1], [0.9, 0.8]) is None
    assert compute_roc_auc([0, 0], [0.9, 0.8]) is None


def test_pr_auc_handles_ties_and_zero_positives():
    # Scores grouped descending:
    # 0.9: TP=1 FP=0, P=1, R=0.5 -> 0.5
    # 0.8 tie group: TP=2 FP=1, P=2/3, R=1.0 -> 0.5 * 2/3
    # 0.1: FP only
    expected = 0.5 * 1.0 + 0.5 * (2.0 / 3.0)
    assert compute_pr_auc([1, 0, 1, 0], [0.9, 0.8, 0.8, 0.1]) == pytest.approx(
        expected, abs=1e-4
    )
    # Tied ordering must not change AP.
    assert compute_pr_auc([1, 0], [0.7, 0.7]) == pytest.approx(0.5)
    assert compute_pr_auc([1, 0], [0.7, 0.7]) == compute_pr_auc([0, 1], [0.7, 0.7])
    assert compute_pr_auc([0, 0, 0], [0.9, 0.5, 0.1]) is None


def test_top_k_and_bottom_k_are_tie_neutral():
    y = [1, 0, 1, 0]
    scores = [0.9, 0.8, 0.7, 0.1]
    assert compute_top_k_precision(y, scores, k_fraction=0.5) == pytest.approx(0.5)
    # Two lowest scores are 0.7 (operating) and 0.1 (closed) -> closure rate 0.5.
    assert compute_bottom_k_closure_rate(y, scores, k_fraction=0.5) == pytest.approx(0.5)

    # All tied: boundary group is averaged neutrally.
    assert compute_top_k_precision([1, 0, 0, 0], [0.5] * 4, k_fraction=0.25) == pytest.approx(0.25)
    assert compute_bottom_k_closure_rate([1, 1, 0, 0], [0.5] * 4, k_fraction=0.25) == pytest.approx(0.5)

    # k must be at least 1 even for tiny fractions.
    assert compute_top_k_precision([1, 0], [0.9, 0.1], k_fraction=0.01) == pytest.approx(1.0)


def test_separation_stats_mean_gap_and_cohens_d():
    stats = compute_separation_stats([1, 1, 0, 0], [80.0, 90.0, 40.0, 50.0])
    assert stats["mean_operating"] == pytest.approx(85.0)
    assert stats["mean_closed"] == pytest.approx(45.0)
    assert stats["mean_gap"] == pytest.approx(40.0)
    assert stats["cohens_d"] > 0.0
    flat = compute_separation_stats([1, 0], [5.0, 5.0])
    assert flat["cohens_d"] == pytest.approx(0.0)


def test_paired_bootstrap_is_deterministic_and_honest_both_directions():
    y = [1, 1, 1, 0, 0, 0]
    strong = [0.95, 0.90, 0.85, 0.30, 0.20, 0.10]
    weak = [0.10, 0.20, 0.30, 0.85, 0.90, 0.95]

    first = paired_bootstrap_auc_delta(y, strong, weak, n_bootstraps=300, seed=7)
    second = paired_bootstrap_auc_delta(y, strong, weak, n_bootstraps=300, seed=7)
    assert first == second
    assert first["delta_roc_auc"] == pytest.approx(1.0)
    assert first["verdict"] == "outperforms"
    assert first["significant"] is True
    assert first["ci_95_low"] > 0.0

    losing = paired_bootstrap_auc_delta(y, weak, strong, n_bootstraps=300, seed=7)
    assert losing["delta_roc_auc"] == pytest.approx(-1.0)
    assert losing["verdict"] == "underperforms"
    assert losing["significant"] is True
    assert losing["ci_95_high"] < 0.0

    identical = paired_bootstrap_auc_delta(y, strong, strong, n_bootstraps=200, seed=7)
    assert identical["delta_roc_auc"] == pytest.approx(0.0)
    assert identical["ci_95_low"] == pytest.approx(0.0)
    assert identical["ci_95_high"] == pytest.approx(0.0)
    assert identical["verdict"] == "inconclusive"
    assert identical["significant"] is False


def test_run_validation_benchmark_end_to_end_and_deterministic():
    report = run_validation_benchmark(
        csv_path=DEFAULT_OUTLETS_CSV,
        n_bootstraps=200,
        seed=42,
    )

    assert report.dataset_summary.total_outlets == 72
    assert report.leakage_audit.total_outlets_scored == 72
    assert report.leakage_audit.zero_leakage_enforced is True
    assert report.leakage_audit.outlets_with_self_excluded >= 12
    assert report.leakage_audit.total_pois_excluded >= 12
    assert "exact_osm_id" in report.leakage_audit.exclusions_by_reason

    assert len(report.models) == 5
    model_ids = {m.model_id for m in report.models}
    assert model_ids == {
        "locentis_lvi",
        "baseline_inverse_competitors",
        "baseline_competitor_count",
        "baseline_anchor_count",
        "baseline_worldpop_density",
    }
    for model in report.models:
        assert model.roc_auc is not None
        assert 0.0 <= model.roc_auc <= 1.0
        assert model.pr_auc is not None
        assert 0.0 <= model.pr_auc <= 1.0
        assert 0.0 <= model.top_20_survival_rate <= 1.0
        assert 0.0 <= model.bottom_20_closure_rate <= 1.0

    assert len(report.comparisons_vs_lvi) == 4
    assert {c.baseline_id for c in report.comparisons_vs_lvi} == model_ids - {"locentis_lvi"}
    for comparison in report.comparisons_vs_lvi:
        assert comparison.verdict in ("outperforms", "underperforms", "inconclusive")
        assert comparison.ci_95_low <= comparison.ci_95_high
        assert comparison.significant == (comparison.verdict != "inconclusive")

    assert any("pilot_benchmark_seed" in caveat for caveat in report.caveats)
    assert "ROC-AUC" in report.honest_verdict
    assert "95% CI" in report.honest_verdict
    assert len(report.scored_outlets) == 72

    repeat = run_validation_benchmark(
        csv_path=DEFAULT_OUTLETS_CSV,
        n_bootstraps=200,
        seed=42,
    )
    assert [m.model_dump() for m in report.models] == [m.model_dump() for m in repeat.models]
    assert [c.model_dump() for c in report.comparisons_vs_lvi] == [
        c.model_dump() for c in repeat.comparisons_vs_lvi
    ]
    assert [r.model_dump() for r in report.scored_outlets] == [
        r.model_dump() for r in repeat.scored_outlets
    ]
    assert report.leakage_audit == repeat.leakage_audit
    assert report.honest_verdict == repeat.honest_verdict


def test_cli_main_writes_json_and_markdown(tmp_path: Path, capsys: pytest.CaptureFixture):
    json_out = tmp_path / "reports" / "validation.json"
    markdown_out = tmp_path / "validation.md"

    exit_code = run_validation.main(
        [
            "--csv",
            str(DEFAULT_OUTLETS_CSV),
            "--bootstraps",
            "50",
            "--seed",
            "42",
            "--json-out",
            str(json_out),
            "--markdown-out",
            str(markdown_out),
        ]
    )

    assert exit_code == 0
    stdout = capsys.readouterr().out
    assert "Locentis Phase 3 Validation Benchmark" in stdout
    assert "Honest verdict:" in stdout
    assert "Leakage audit:" in stdout

    assert json_out.exists()
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert len(payload["models"]) == 5
    assert len(payload["comparisons_vs_lvi"]) == 4
    assert payload["leakage_audit"]["zero_leakage_enforced"] is True
    assert payload["dataset_summary"]["total_outlets"] == 72

    assert markdown_out.exists()
    markdown = markdown_out.read_text(encoding="utf-8")
    assert "# Locentis Validation Benchmark Report" in markdown
    assert "## Model Benchmark" in markdown
    assert "## Pairwise Comparisons vs. LVI" in markdown
    assert "## Leakage Audit" in markdown
    assert "## Caveats" in markdown
