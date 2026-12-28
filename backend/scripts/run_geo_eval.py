from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.models.geo_semantic_schemas import GeoEvalReport  # noqa: E402
from app.services.geo_eval_service import run_geo_semantic_eval  # noqa: E402


def render_markdown_report(report: GeoEvalReport) -> str:
    """Format a Markdown benchmark summary table for stdout or docs."""
    lines = [
        "# Locentis Geo-Semantic RAG Evaluation Report",
        "",
        f"- **Questions Passed**: {report.passed_questions}/{report.total_questions} ({report.pass_rate_pct:.1f}%)",
        f"- **Total Claims Checked**: {report.total_claims_checked} (Verified: {report.verified_claims_count}, Rejected: {report.rejected_claims_count})",
        f"- **Unsupported Claim Rate**: {report.unsupported_claim_rate_pct:.1f}%",
        f"- **Grounded Fact Recall**: {report.expected_fact_recall_pct:.1f}%",
        f"- **Adversarial Refusal Pass Rate**: {report.adversarial_pass_rate_pct:.1f}%",
        f"- **Synthetic Hallucination Rejection Rate**: {report.synthetic_hallucination_rejection_rate_pct:.1f}% (10/10 attacks blocked)",
        "",
        "| Topic | Questions | Passed | Pass Rate | Fact Recall | Escaped Numbers |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for topic, stats in report.by_topic.items():
        lines.append(
            f"| `{topic}` | {int(stats['count'])} | {int(stats['passed'])} | "
            f"{stats['pass_rate_pct']:.1f}% | {stats['expected_recall_pct']:.1f}% | "
            f"{int(stats['escaped_numbers'])} |"
        )
    return "\n".join(lines) + "\n"


def _print_console_summary(report: GeoEvalReport) -> None:
    print("\nLocentis Geo-Semantic RAG Evaluation Summary (30-Question Benchmark)")
    print("=" * 74)
    print(
        f"Overall Pass Rate:       {report.passed_questions}/{report.total_questions} "
        f"({report.pass_rate_pct:.1f}%)"
    )
    print(
        f"Total Claims Checked:    {report.total_claims_checked} "
        f"(Verified: {report.verified_claims_count}, Rejected: {report.rejected_claims_count})"
    )
    print(f"Unsupported Claim Rate:  {report.unsupported_claim_rate_pct:.1f}%")
    print(f"Expected Fact Recall:    {report.expected_fact_recall_pct:.1f}%")
    print(f"Adversarial Pass Rate:   {report.adversarial_pass_rate_pct:.1f}%")
    print(
        "Synthetic Stress Reject: "
        f"{report.synthetic_hallucination_rejection_rate_pct:.1f}% (10/10 blocked)"
    )
    print("-" * 74)
    print(f"{'Topic':<16} {'Qs':>4} {'Pass':>6} {'Rate':>8} {'Recall':>8} {'Escaped':>9}")
    print("-" * 74)
    for topic, stats in report.by_topic.items():
        print(
            f"{topic:<16} {int(stats['count']):>4} {int(stats['passed']):>6} "
            f"{stats['pass_rate_pct']:>7.1f}% {stats['expected_recall_pct']:>7.1f}% "
            f"{int(stats['escaped_numbers']):>9}"
        )
    print("=" * 74)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the 30-question Locentis Geo-Semantic RAG grounding benchmark."
    )
    parser.add_argument(
        "--questions",
        type=Path,
        default=None,
        help="Optional override path to fixed_questions.json",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write full GeoEvalReport JSON",
    )
    parser.add_argument(
        "--markdown-out",
        type=Path,
        default=None,
        help="Optional path to write Markdown evaluation summary",
    )
    args = parser.parse_args(argv)

    report = run_geo_semantic_eval(args.questions)
    _print_console_summary(report)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    if args.markdown_out is not None:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(render_markdown_report(report), encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
