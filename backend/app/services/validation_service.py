from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.models.schemas import PopulationMetrics
from app.models.validation_schemas import (
    LeakageAuditSummary,
    ModelBenchmarkMetrics,
    OutletScoredRow,
    PairwiseComparison,
    SliceBenchmark,
    ValidationReport,
)
from app.services.isochrone_service import (
    build_fallback_isochrone,
    compute_polygon_area_sqkm,
)
from app.services.scoring_service import score_site
from app.services.validation_loader import (
    load_pilot_osm_pois_for_outlet,
    load_validation_dataset,
    load_validation_dataset_from_text,
)
from app.services.validation_metrics import (
    compute_bottom_k_closure_rate,
    compute_pr_auc,
    compute_roc_auc,
    compute_separation_stats,
    compute_top_k_precision,
    paired_bootstrap_auc_delta,
)
from app.services.worldpop_service import estimate_catchment_population

DEFAULT_RADIUS_M = 1000
DEFAULT_TRAVEL_TIME_MIN = 15
TOP_K_FRACTION = 0.20

MODEL_SPECS: Tuple[Tuple[str, str, str], ...] = (
    (
        "locentis_lvi",
        "Locentis Viability Index",
        "Full category-aware LVI score combining demand, competition, synergy, accessibility, and WorldPop demand.",
    ),
    (
        "baseline_inverse_competitors",
        "Inverse Competitor Count",
        "Naive heuristic: fewer nearby competitors is better (-competitor_count).",
    ),
    (
        "baseline_competitor_count",
        "Competitor Count",
        "Naive clustering heuristic: more nearby competitors signals a proven market (+competitor_count).",
    ),
    (
        "baseline_anchor_count",
        "Demand Anchor Count",
        "Counts nearby commercial and transit demand anchors (+demand_anchor_count).",
    ),
    (
        "baseline_worldpop_density",
        "WorldPop Residential Density",
        "Ranks sites by residential population density in the catchment (+density_per_sqkm).",
    ),
)

BASELINE_IDS: Tuple[str, ...] = tuple(
    spec[0] for spec in MODEL_SPECS if spec[0] != "locentis_lvi"
)


def _resolve_catchment(
    outlet: Any,
) -> Tuple[Optional[Dict[str, Any]], float, int]:
    """Resolve deterministic offline catchment polygon, area, and effective radius."""
    if outlet.service_mode == "delivery":
        polygon = build_fallback_isochrone(
            lat=outlet.lat,
            lng=outlet.lng,
            travel_time_min=DEFAULT_TRAVEL_TIME_MIN,
        )
        area_sqkm = compute_polygon_area_sqkm(polygon)
        effective_radius_m = max(
            400,
            int(round(math.sqrt(max(0.01, area_sqkm) * 1_000_000.0 / math.pi))),
        )
        return polygon, float(area_sqkm), effective_radius_m
    area_sqkm = round(math.pi * (DEFAULT_RADIUS_M / 1000.0) ** 2, 2)
    return None, float(area_sqkm), DEFAULT_RADIUS_M


def _build_model_metrics(
    model_id: str,
    label: str,
    description: str,
    y_true: List[int],
    scores: List[float],
    base_survival_rate: float,
) -> ModelBenchmarkMetrics:
    roc_auc = compute_roc_auc(y_true, scores)
    pr_auc = compute_pr_auc(y_true, scores)
    top_survival = compute_top_k_precision(
        y_true, scores, k_fraction=TOP_K_FRACTION
    )
    bottom_closure = compute_bottom_k_closure_rate(
        y_true, scores, k_fraction=TOP_K_FRACTION
    )
    separation = compute_separation_stats(y_true, scores)
    lift = top_survival / base_survival_rate if base_survival_rate > 0 else 0.0
    return ModelBenchmarkMetrics(
        model_id=model_id,
        label=label,
        description=description,
        roc_auc=roc_auc,
        pr_auc=pr_auc,
        top_20_survival_rate=round(top_survival, 6),
        top_20_lift_vs_base=round(lift, 6),
        bottom_20_closure_rate=round(bottom_closure, 6),
        mean_operating=separation["mean_operating"],
        mean_closed=separation["mean_closed"],
        mean_gap=separation["mean_gap"],
        cohens_d=separation["cohens_d"],
    )


def _build_slice(
    slice_key: str,
    indices: List[int],
    y_true: List[int],
    scores_by_model: Dict[str, List[float]],
) -> Optional[SliceBenchmark]:
    sub_y = [y_true[i] for i in indices]
    operating = sum(1 for y in sub_y if y == 1)
    closed = len(sub_y) - operating
    if operating == 0 or closed == 0:
        return None

    lvi_auc = compute_roc_auc(sub_y, [scores_by_model["locentis_lvi"][i] for i in indices])
    if lvi_auc is None:
        return None

    best_id: Optional[str] = None
    best_auc: Optional[float] = None
    for baseline_id in BASELINE_IDS:
        baseline_auc = compute_roc_auc(
            sub_y, [scores_by_model[baseline_id][i] for i in indices]
        )
        if baseline_auc is None:
            continue
        if best_auc is None or baseline_auc > best_auc:
            best_auc = baseline_auc
            best_id = baseline_id
    if best_id is None or best_auc is None:
        return None

    return SliceBenchmark(
        slice_key=slice_key,
        sample_size=len(indices),
        operating_count=operating,
        closed_count=closed,
        lvi_roc_auc=lvi_auc,
        best_baseline_id=best_id,
        best_baseline_roc_auc=best_auc,
        delta_vs_best_baseline=round(lvi_auc - best_auc, 6),
    )


def _build_slices(
    outlets: List[Any],
    y_true: List[int],
    scores_by_model: Dict[str, List[float]],
    getter: Any,
) -> Tuple[List[SliceBenchmark], List[str]]:
    groups: Dict[str, List[int]] = {}
    for idx, outlet in enumerate(outlets):
        key = str(getter(outlet))
        groups.setdefault(key, []).append(idx)

    results: List[SliceBenchmark] = []
    omitted: List[str] = []
    for key in sorted(groups.keys()):
        item = _build_slice(key, groups[key], y_true, scores_by_model)
        if item is None:
            omitted.append(key)
        else:
            results.append(item)
    return results, omitted


def run_validation_benchmark(
    csv_path: Optional[Path] = None,
    n_bootstraps: int = 1000,
    seed: int = 42,
    include_scored_rows: bool = True,
    csv_content: Optional[str] = None,
) -> ValidationReport:
    """Run leave-one-out backtesting across all outlets and compare LVI to naive baselines."""
    if csv_content is not None:
        outlets, dataset_summary = load_validation_dataset_from_text(csv_content)
    else:
        outlets, dataset_summary = load_validation_dataset(csv_path)
    total = len(outlets)
    if total == 0:
        raise ValueError("Validation dataset is empty; cannot run benchmark.")

    y_true = [1 if outlet.status == "operating" else 0 for outlet in outlets]
    operating_count = sum(y_true)
    closed_count = total - operating_count
    base_survival_rate = round(operating_count / total, 6) if total else 0.0

    scores_by_model: Dict[str, List[float]] = {spec[0]: [] for spec in MODEL_SPECS}
    scored_rows: List[OutletScoredRow] = []

    outlets_with_self_excluded = 0
    total_pois_excluded = 0
    exclusions_by_reason: Dict[str, int] = {}

    for outlet in outlets:
        pois, exclusion = load_pilot_osm_pois_for_outlet(
            outlet,
            radius_m=DEFAULT_RADIUS_M,
            travel_time_min=DEFAULT_TRAVEL_TIME_MIN,
        )
        polygon, area_sqkm, effective_radius_m = _resolve_catchment(outlet)
        city_name = outlet.city_slug.title()
        pop_dict = estimate_catchment_population(
            lat=outlet.lat,
            lng=outlet.lng,
            radius_m=effective_radius_m,
            area_sqkm=area_sqkm,
            polygon=polygon,
            city_name=city_name,
        )
        pop_metrics = PopulationMetrics(**pop_dict)
        scoring = score_site(
            lat=outlet.lat,
            lng=outlet.lng,
            radius_m=DEFAULT_RADIUS_M,
            business_category=str(outlet.business_category),
            pois=pois,
            city_name=city_name,
            weights=None,
            service_mode=str(outlet.service_mode),
            effective_radius_m=effective_radius_m,
            population=pop_metrics,
            area_sqkm=area_sqkm,
            polygon=polygon,
        )

        competitor_count = len(pois.get("competitors", []))
        anchor_count = len(pois.get("demand_anchors", []))
        density = int(pop_metrics.density_per_sqkm)

        scores_by_model["locentis_lvi"].append(float(scoring.viability_score))
        scores_by_model["baseline_inverse_competitors"].append(float(-competitor_count))
        scores_by_model["baseline_competitor_count"].append(float(competitor_count))
        scores_by_model["baseline_anchor_count"].append(float(anchor_count))
        scores_by_model["baseline_worldpop_density"].append(float(density))

        if exclusion.excluded_count > 0:
            outlets_with_self_excluded += 1
        total_pois_excluded += exclusion.excluded_count
        for reason, count in exclusion.exclusion_reason_counts.items():
            exclusions_by_reason[reason] = exclusions_by_reason.get(reason, 0) + int(count)

        if include_scored_rows:
            scored_rows.append(
                OutletScoredRow(
                    outlet_id=outlet.outlet_id,
                    name=outlet.name,
                    city_slug=outlet.city_slug,
                    business_category=outlet.business_category,
                    service_mode=outlet.service_mode,
                    status=outlet.status,
                    lvi_score=float(scoring.viability_score),
                    lvi_grade=str(scoring.grade),
                    competitor_count=competitor_count,
                    anchor_count=anchor_count,
                    population_density_per_sqkm=density,
                    self_excluded_count=int(exclusion.excluded_count),
                    audit_tier=outlet.audit_tier,
                )
            )

    models: List[ModelBenchmarkMetrics] = []
    for model_id, label, description in MODEL_SPECS:
        models.append(
            _build_model_metrics(
                model_id=model_id,
                label=label,
                description=description,
                y_true=y_true,
                scores=scores_by_model[model_id],
                base_survival_rate=base_survival_rate,
            )
        )
    metrics_by_id = {model.model_id: model for model in models}
    lvi_auc = float(metrics_by_id["locentis_lvi"].roc_auc or 0.0)

    comparisons: List[PairwiseComparison] = []
    for baseline_id in BASELINE_IDS:
        baseline_metrics = metrics_by_id[baseline_id]
        baseline_auc = float(baseline_metrics.roc_auc or 0.0)
        bootstrap = paired_bootstrap_auc_delta(
            y_true,
            scores_by_model["locentis_lvi"],
            scores_by_model[baseline_id],
            n_bootstraps=n_bootstraps,
            seed=seed,
        )
        if bootstrap["verdict"] == "outperforms":
            direction = f"outperforms {baseline_metrics.label}"
        elif bootstrap["verdict"] == "underperforms":
            direction = f"underperforms {baseline_metrics.label}"
        else:
            delta = float(bootstrap["delta_roc_auc"])
            observed = "positive" if delta > 0 else ("negative" if delta < 0 else "neutral")
            direction = (
                f"is statistically indistinguishable from {baseline_metrics.label} "
                f"(observed direction {observed})"
            )
        summary = (
            f"LVI ROC-AUC {lvi_auc:.3f} vs. {baseline_metrics.label} {baseline_auc:.3f}; "
            f"Δ {float(bootstrap['delta_roc_auc']):+.3f} "
            f"(95% CI [{float(bootstrap['ci_95_low']):+.3f}, "
            f"{float(bootstrap['ci_95_high']):+.3f}], "
            f"p={float(bootstrap['p_value_two_sided']):.3f}); LVI {direction}."
        )
        comparisons.append(
            PairwiseComparison(
                baseline_id=baseline_id,
                baseline_label=baseline_metrics.label,
                lvi_roc_auc=lvi_auc,
                baseline_roc_auc=baseline_auc,
                delta_roc_auc=float(bootstrap["delta_roc_auc"]),
                ci_95_low=float(bootstrap["ci_95_low"]),
                ci_95_high=float(bootstrap["ci_95_high"]),
                p_value_two_sided=float(bootstrap["p_value_two_sided"]),
                significant=bool(bootstrap["significant"]),
                verdict=bootstrap["verdict"],
                summary=summary,
            )
        )

    by_city, omitted_city = _build_slices(
        outlets, y_true, scores_by_model, lambda o: o.city_slug
    )
    by_service_mode, omitted_mode = _build_slices(
        outlets, y_true, scores_by_model, lambda o: o.service_mode
    )
    by_category, omitted_category = _build_slices(
        outlets, y_true, scores_by_model, lambda o: o.business_category
    )

    best_baseline_id = max(
        BASELINE_IDS,
        key=lambda bid: float(metrics_by_id[bid].roc_auc or 0.0),
    )
    best_baseline = metrics_by_id[best_baseline_id]
    best_comparison = next(c for c in comparisons if c.baseline_id == best_baseline_id)
    best_auc = float(best_baseline.roc_auc or 0.0)
    if best_comparison.verdict == "outperforms":
        relation = (
            f"statistically outperforms {best_baseline.label} "
            "(95% CI lower bound above 0)"
        )
    elif best_comparison.verdict == "underperforms":
        relation = (
            f"statistically underperforms {best_baseline.label} "
            "(95% CI upper bound below 0)"
        )
    else:
        observed = (
            "positive"
            if best_comparison.delta_roc_auc > 0
            else ("negative" if best_comparison.delta_roc_auc < 0 else "neutral")
        )
        relation = (
            f"is statistically indistinguishable from {best_baseline.label} "
            f"(95% CI includes 0; observed direction {observed})"
        )
    honest_verdict = (
        f"Locentis LVI reaches ROC-AUC {lvi_auc:.3f} vs. best naive baseline "
        f"{best_baseline.label} ({best_auc:.3f}); exact Δ ROC-AUC "
        f"{best_comparison.delta_roc_auc:+.3f} "
        f"(95% CI [{best_comparison.ci_95_low:+.3f}, "
        f"{best_comparison.ci_95_high:+.3f}], paired bootstrap "
        f"p={best_comparison.p_value_two_sided:.3f}, n={total}, "
        f"{operating_count} operating vs. {closed_count} closed). "
        f"LVI {relation}."
    )

    caveats: List[str] = []
    seed_count = sum(1 for o in outlets if o.audit_tier == "pilot_benchmark_seed")
    field_count = total - seed_count
    if seed_count > 0:
        caveats.append(
            f"Provenance: {seed_count}/{total} outlets use "
            "audit_tier='pilot_benchmark_seed' (seed/desk benchmark, not field-verified "
            "outcomes); treat results as directional until field_verified rows replace them."
        )
    if field_count > 0:
        caveats.append(
            f"Provenance: {field_count}/{total} outlets are audit_tier='field_verified'."
        )
    if comparisons:
        max_width = max(
            c.ci_95_high - c.ci_95_low for c in comparisons
        )
        caveats.append(
            f"Sample size is n={total} outlets ({operating_count} operating, "
            f"{closed_count} closed); paired bootstrap 95% CI widths reach "
            f"{max_width:.3f} ROC-AUC points, so narrow slices are directional only."
        )
    caveats.append(
        "Catchments are scored offline from curated OSM pilot snapshots with no live "
        "Overpass calls; missing or stale OSM POIs may understate nearby competitors or "
        "demand anchors."
    )
    omitted_slices = (
        [f"city:{k}" for k in omitted_city]
        + [f"service_mode:{k}" for k in omitted_mode]
        + [f"category:{k}" for k in omitted_category]
    )
    if omitted_slices:
        caveats.append(
            "Slices without both operating and closed outlets were omitted: "
            + ", ".join(omitted_slices)
            + "."
        )
    caveats.append(
        f"Leave-one-out self-exclusion removed {total_pois_excluded} self-POI(s) across "
        f"{outlets_with_self_excluded} outlets before any model was scored "
        f"(zero_leakage_enforced=True)."
    )

    leakage_audit = LeakageAuditSummary(
        total_outlets_scored=total,
        outlets_with_self_excluded=outlets_with_self_excluded,
        total_pois_excluded=total_pois_excluded,
        exclusions_by_reason=exclusions_by_reason,
        zero_leakage_enforced=True,
    )

    return ValidationReport(
        dataset_summary=dataset_summary,
        base_survival_rate=base_survival_rate,
        leakage_audit=leakage_audit,
        models=models,
        comparisons_vs_lvi=comparisons,
        by_city=by_city,
        by_service_mode=by_service_mode,
        by_category=by_category,
        honest_verdict=honest_verdict,
        caveats=caveats,
        scored_outlets=scored_rows,
    )
