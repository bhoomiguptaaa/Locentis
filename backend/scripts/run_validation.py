from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.models.validation_schemas import ValidationReport  # noqa: E402
from app.services.validation_service import run_validation_benchmark  # noqa: E402

DEFAULT_CSV = BACKEND_ROOT / "data" / "validation" / "pilot_outlets.csv"


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run leave-one-out validation benchmark for Locentis LVI vs. naive baselines."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV,
        help=f"Validation outlets CSV (default: {DEFAULT_CSV})",
    )
    parser.add_argument(
        "--bootstraps",
        type=int,
        default=1000,
        help="Paired bootstrap resamples per baseline (default: 1000)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for deterministic bootstrap (default: 42)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write the full ValidationReport JSON",
    )
    parser.add_argument(
        "--markdown-out",
        type=Path,
        default=None,
        help="Optional path to write a Markdown benchmark report",
    )
    return parser.parse_args(argv)


def format_stdout_report(report: ValidationReport) -> str:
    summary = report.dataset_summary
    audit = report.leakage_audit
    lines: List[str] = []
    lines.append("Locentis Phase 3 Validation Benchmark (Leave-One-Out)")
    lines.append("=" * 72)
    lines.append(
        f"Dataset: {summary.total_outlets} outlets | operating {summary.operating_count} | "
        f"closed {summary.closed_count} | base survival {report.base_survival_rate * 100:.1f}%"
    )
    lines.append(
        f"Leakage audit: scored {audit.total_outlets_scored} | "
        f"outlets with self-excluded POIs {audit.outlets_with_self_excluded} | "
        f"POIs excluded {audit.total_pois_excluded} | "
        f"zero_leakage_enforced={audit.zero_leakage_enforced}"
    )
    if audit.exclusions_by_reason:
        lines.append(
            "Exclusion reasons: "
            + ", ".join(
                f"{reason}={count}"
                for reason, count in sorted(audit.exclusions_by_reason.items())
            )
        )
    lines.append("")
    header = (
        f"{'Model':<34} {'ROC-AUC':>8} {'PR-AUC':>8} "
        f"{'Top20%Surv':>11} {'Lift':>7} {'Bot20%Close':>12}"
    )
    lines.append(header)
    lines.append("-" * len(header))
    for model in report.models:
        roc = f"{model.roc_auc:.3f}" if model.roc_auc is not None else "  n/a"
        pr = f"{model.pr_auc:.3f}" if model.pr_auc is not None else "  n/a"
        lines.append(
            f"{model.label:<34} {roc:>8} {pr:>8} "
            f"{model.top_20_survival_rate * 100:>10.1f}% "
            f"{model.top_20_lift_vs_base:>6.2f}x "
            f"{model.bottom_20_closure_rate * 100:>11.1f}%"
        )
    lines.append("")
    lines.append("Pairwise vs. LVI (paired bootstrap ROC-AUC delta):")
    pair_header = (
        f"{'Baseline':<34} {'Δ ROC-AUC':>10} {'95% CI':>21} {'p':>8} {'Verdict':>15}"
    )
    lines.append(pair_header)
    lines.append("-" * len(pair_header))
    for comparison in report.comparisons_vs_lvi:
        ci = f"[{comparison.ci_95_low:+.3f}, {comparison.ci_95_high:+.3f}]"
        lines.append(
            f"{comparison.baseline_label:<34} "
            f"{comparison.delta_roc_auc:>+10.3f} {ci:>21} "
            f"{comparison.p_value_two_sided:>8.3f} {comparison.verdict:>15}"
        )
    lines.append("")
    lines.append("Slices:")
    for label, slices in (
        ("city", report.by_city),
        ("service_mode", report.by_service_mode),
        ("category", report.by_category),
    ):
        for item in slices:
            lines.append(
                f"  {label}={item.slice_key} (n={item.sample_size}): "
                f"LVI AUC {item.lvi_roc_auc:.3f} vs. best baseline "
                f"{item.best_baseline_id} {item.best_baseline_roc_auc:.3f} "
                f"(Δ {item.delta_vs_best_baseline:+.3f})"
            )
    lines.append("")
    lines.append(f"Honest verdict: {report.honest_verdict}")
    lines.append("Caveats:")
    for caveat in report.caveats:
        lines.append(f"  - {caveat}")
    return "\n".join(lines)


def format_markdown_report(report: ValidationReport) -> str:
    summary = report.dataset_summary
    audit = report.leakage_audit
    lines: List[str] = []
    lines.append("# Locentis Validation Benchmark Report")
    lines.append("")
    lines.append("## Dataset Summary")
    lines.append("")
    lines.append(f"- Total outlets: {summary.total_outlets}")
    lines.append(f"- Operating: {summary.operating_count}")
    lines.append(f"- Closed: {summary.closed_count}")
    lines.append(f"- Closure rate: {summary.closure_rate_pct}%")
    lines.append(f"- Base survival rate: {report.base_survival_rate * 100:.1f}%")
    if summary.survivorship_warnings:
        lines.append("- Survivorship warnings:")
        for warning in summary.survivorship_warnings:
            lines.append(f"  - {warning}")
    else:
        lines.append("- Survivorship warnings: none")
    lines.append("")
    lines.append("## Model Benchmark")
    lines.append("")
    lines.append(
        "| Model | ROC-AUC | PR-AUC | Top 20% Survival | Lift vs. Base | "
        "Bottom 20% Closure | Cohen's d |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for model in report.models:
        roc = f"{model.roc_auc:.3f}" if model.roc_auc is not None else "n/a"
        pr = f"{model.pr_auc:.3f}" if model.pr_auc is not None else "n/a"
        lines.append(
            f"| {model.label} | {roc} | {pr} | "
            f"{model.top_20_survival_rate * 100:.1f}% | "
            f"{model.top_20_lift_vs_base:.2f}x | "
            f"{model.bottom_20_closure_rate * 100:.1f}% | "
            f"{model.cohens_d:.2f} |"
        )
    lines.append("")
    lines.append("## Pairwise Comparisons vs. LVI")
    lines.append("")
    lines.append(
        "| Baseline | LVI ROC-AUC | Baseline ROC-AUC | Δ ROC-AUC | 95% CI | "
        "p-value | Significant | Verdict |"
    )
    lines.append("|---|---:|---:|---:|---|---:|---|---|")
    for comparison in report.comparisons_vs_lvi:
        ci = f"[{comparison.ci_95_low:+.3f}, {comparison.ci_95_high:+.3f}]"
        lines.append(
            f"| {comparison.baseline_label} | {comparison.lvi_roc_auc:.3f} | "
            f"{comparison.baseline_roc_auc:.3f} | {comparison.delta_roc_auc:+.3f} | "
            f"{ci} | {comparison.p_value_two_sided:.3f} | "
            f"{comparison.significant} | {comparison.verdict} |"
        )
    lines.append("")
    lines.append("## Slice Benchmarks")
    lines.append("")
    for title, slices in (
        ("By City", report.by_city),
        ("By Service Mode", report.by_service_mode),
        ("By Category", report.by_category),
    ):
        lines.append(f"### {title}")
        lines.append("")
        if not slices:
            lines.append("No slices with both operating and closed outlets.")
            lines.append("")
            continue
        lines.append(
            "| Slice | n | Operating | Closed | LVI ROC-AUC | Best Baseline | "
            "Baseline ROC-AUC | Δ vs. Best |"
        )
        lines.append("|---|---:|---:|---:|---:|---|---:|---:|")
        for item in slices:
            lines.append(
                f"| {item.slice_key} | {item.sample_size} | {item.operating_count} | "
                f"{item.closed_count} | {item.lvi_roc_auc:.3f} | "
                f"{item.best_baseline_id} | {item.best_baseline_roc_auc:.3f} | "
                f"{item.delta_vs_best_baseline:+.3f} |"
            )
        lines.append("")
    lines.append("## Leakage Audit (Leave-One-Out Self-Exclusion)")
    lines.append("")
    lines.append(f"- Total outlets scored: {audit.total_outlets_scored}")
    lines.append(
        f"- Outlets with self-excluded POIs: {audit.outlets_with_self_excluded}"
    )
    lines.append(f"- Total POIs excluded: {audit.total_pois_excluded}")
    lines.append(f"- Zero leakage enforced: {audit.zero_leakage_enforced}")
    for reason, count in sorted(audit.exclusions_by_reason.items()):
        lines.append(f"- Reason `{reason}`: {count}")
    lines.append("")
    lines.append("## Honest Verdict")
    lines.append("")
    lines.append(report.honest_verdict)
    lines.append("")
    lines.append("## Caveats")
    lines.append("")
    for caveat in report.caveats:
        lines.append(f"- {caveat}")
    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    report = run_validation_benchmark(
        csv_path=args.csv,
        n_bootstraps=args.bootstraps,
        seed=args.seed,
    )

    print(format_stdout_report(report))

    if args.json_out is not None:
        json_path = Path(args.json_out)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\n[validation] Wrote JSON report: {json_path}")

    if args.markdown_out is not None:
        markdown_path = Path(args.markdown_out)
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(format_markdown_report(report), encoding="utf-8")
        print(f"[validation] Wrote Markdown report: {markdown_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
