from __future__ import annotations

import math
import random
import statistics
from typing import Any, Dict, List, Optional, Tuple


def _validate_vectors(y_true: List[int], y_score: List[float]) -> None:
    if len(y_true) != len(y_score):
        raise ValueError("y_true and y_score must have the same length.")


def compute_roc_auc(y_true: List[int], y_score: List[float]) -> Optional[float]:
    """Exact tie-aware rank-based ROC-AUC (Mann-Whitney U); None if one class only."""
    _validate_vectors(y_true, y_score)
    n_pos = sum(1 for label in y_true if int(label) == 1)
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None

    order = sorted(range(len(y_score)), key=lambda i: float(y_score[i]))
    n = len(order)
    avg_ranks = [0.0] * n
    idx = 0
    while idx < n:
        end = idx + 1
        current_score = float(y_score[order[idx]])
        while end < n and float(y_score[order[end]]) == current_score:
            end += 1
        avg_rank = (idx + 1 + end) / 2.0
        for pos in range(idx, end):
            avg_ranks[order[pos]] = avg_rank
        idx = end

    rank_sum_pos = sum(
        avg_ranks[i] for i in range(n) if int(y_true[i]) == 1
    )
    u_stat = rank_sum_pos - (n_pos * (n_pos + 1)) / 2.0
    return round(u_stat / (n_pos * n_neg), 6)


def _group_by_score_desc(
    y_true: List[int], y_score: List[float]
) -> List[Tuple[float, int, int]]:
    groups: Dict[float, List[int]] = {}
    for label, score in zip(y_true, y_score):
        score_key = float(score)
        counts = groups.setdefault(score_key, [0, 0])
        counts[1 if int(label) == 1 else 0] += 1
    return [
        (score, counts[0], counts[1])
        for score, counts in sorted(groups.items(), key=lambda item: item[0], reverse=True)
    ]


def compute_pr_auc(y_true: List[int], y_score: List[float]) -> Optional[float]:
    """Average Precision (step PR-AUC) with tied scores aggregated into one group."""
    _validate_vectors(y_true, y_score)
    total_pos = sum(1 for label in y_true if int(label) == 1)
    if total_pos == 0:
        return None

    tp = 0
    fp = 0
    prev_recall = 0.0
    ap = 0.0
    for _score, neg_count, pos_count in _group_by_score_desc(y_true, y_score):
        tp += pos_count
        fp += neg_count
        if pos_count == 0:
            continue
        precision = tp / (tp + fp)
        recall = tp / total_pos
        ap += (recall - prev_recall) * precision
        prev_recall = recall
    return round(ap, 6)


def _k_for(n: int, k_fraction: float) -> int:
    if n <= 0:
        return 0
    k = int(round(n * float(k_fraction)))
    return max(1, min(n, k))


def _boundary_rate(
    y_true: List[int], y_score: List[float], k: int, *,
    descending: bool,
    target_label: int,
) -> float:
    if k <= 0:
        return 0.0
    items = sorted(
        zip((float(s) for s in y_score), (1 if int(y) == 1 else 0 for y in y_true)),
        key=lambda item: item[0],
        reverse=descending,
    )
    selected_count = 0
    expected_hits = 0.0
    idx = 0
    n = len(items)
    while idx < n and selected_count < k:
        end = idx + 1
        score = items[idx][0]
        while end < n and items[end][0] == score:
            end += 1
        group = items[idx:end]
        group_size = len(group)
        remaining = k - selected_count
        group_hits = sum(1 for _s, label in group if label == target_label)
        if group_size <= remaining:
            expected_hits += group_hits
            selected_count += group_size
        else:
            expected_hits += remaining * (group_hits / group_size)
            selected_count = k
        idx = end
    return round(expected_hits / k, 6)


def compute_top_k_precision(
    y_true: List[int],
    y_score: List[float],
    k_fraction: float = 0.20,
) -> float:
    """Survival rate among the top k highest-scoring sites with tie-neutral boundary."""
    _validate_vectors(y_true, y_score)
    k = _k_for(len(y_true), k_fraction)
    return _boundary_rate(y_true, y_score, k, descending=True, target_label=1)


def compute_bottom_k_closure_rate(
    y_true: List[int],
    y_score: List[float],
    k_fraction: float = 0.20,
) -> float:
    """Closure rate among the bottom k lowest-scoring sites with tie-neutral boundary."""
    _validate_vectors(y_true, y_score)
    k = _k_for(len(y_true), k_fraction)
    return _boundary_rate(y_true, y_score, k, descending=False, target_label=0)


def compute_separation_stats(
    y_true: List[int], y_score: List[float]
) -> Dict[str, float]:
    """Mean score gap and pooled Cohen's d between operating and closed outlets."""
    _validate_vectors(y_true, y_score)
    operating = [float(s) for y, s in zip(y_true, y_score) if int(y) == 1]
    closed = [float(s) for y, s in zip(y_true, y_score) if int(y) == 0]

    mean_operating = statistics.fmean(operating) if operating else 0.0
    mean_closed = statistics.fmean(closed) if closed else 0.0
    mean_gap = mean_operating - mean_closed

    var_op = statistics.variance(operating) if len(operating) > 1 else 0.0
    var_cl = statistics.variance(closed) if len(closed) > 1 else 0.0
    n_op, n_cl = len(operating), len(closed)
    pooled_var = 0.0
    if n_op + n_cl > 2:
        denom = n_op + n_cl - 2
        if denom > 0:
            pooled_var = ((n_op - 1) * var_op + (n_cl - 1) * var_cl) / denom
    pooled_std = math.sqrt(max(0.0, pooled_var))
    cohens_d = 0.0 if pooled_std <= 0.0 else mean_gap / pooled_std

    return {
        "mean_operating": round(mean_operating, 6),
        "mean_closed": round(mean_closed, 6),
        "mean_gap": round(mean_gap, 6),
        "cohens_d": round(cohens_d, 6),
    }


def _percentile(sorted_values: List[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * q
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return sorted_values[lower] * (1.0 - fraction) + sorted_values[upper] * fraction


def paired_bootstrap_auc_delta(
    y_true: List[int],
    score_a: List[float],
    score_b: List[float],
    n_bootstraps: int = 1000,
    seed: int = 42,
) -> Dict[str, Any]:
    """Paired bootstrap of ROC-AUC difference (A - B) with deterministic resampling."""
    _validate_vectors(y_true, score_a)
    _validate_vectors(y_true, score_b)
    auc_a = compute_roc_auc(y_true, score_a)
    auc_b = compute_roc_auc(y_true, score_b)
    if auc_a is None or auc_b is None:
        raise ValueError(
            "paired_bootstrap_auc_delta requires both operating and closed labels."
        )
    observed_delta = auc_a - auc_b

    rng = random.Random(seed)
    n = len(y_true)
    deltas: List[float] = []
    for _ in range(max(0, int(n_bootstraps))):
        indices = [rng.randrange(n) for _ in range(n)]
        y_boot = [y_true[i] for i in indices]
        if all(int(y) == 1 for y in y_boot) or all(int(y) == 0 for y in y_boot):
            continue
        a_boot = [score_a[i] for i in indices]
        b_boot = [score_b[i] for i in indices]
        boot_a = compute_roc_auc(y_boot, a_boot)
        boot_b = compute_roc_auc(y_boot, b_boot)
        if boot_a is None or boot_b is None:
            continue
        deltas.append(boot_a - boot_b)

    if deltas:
        deltas.sort()
        ci_low = _percentile(deltas, 0.025)
        ci_high = _percentile(deltas, 0.975)
        n_le = sum(1 for d in deltas if d <= 0.0)
        n_ge = sum(1 for d in deltas if d >= 0.0)
        p_value = min(1.0, 2.0 * min(n_le, n_ge) / len(deltas))
    else:
        ci_low = 0.0
        ci_high = 0.0
        p_value = 1.0

    if ci_low > 0.0:
        verdict = "outperforms"
    elif ci_high < 0.0:
        verdict = "underperforms"
    else:
        verdict = "inconclusive"

    return {
        "delta_roc_auc": round(observed_delta, 6),
        "ci_95_low": round(ci_low, 6),
        "ci_95_high": round(ci_high, 6),
        "p_value_two_sided": round(p_value, 6),
        "significant": verdict != "inconclusive",
        "verdict": verdict,
    }
