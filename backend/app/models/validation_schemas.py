from __future__ import annotations

import math
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.models.schemas import (
    INDIA_LAT_MAX,
    INDIA_LAT_MIN,
    INDIA_LNG_MAX,
    INDIA_LNG_MIN,
    BusinessCategory,
    ServiceMode,
)

OutletStatus = Literal["operating", "closed"]
AuditTier = Literal["pilot_benchmark_seed", "field_verified"]


class ValidationOutlet(BaseModel):
    """Ground-truth outlet record used for backtesting and leave-one-out scoring."""

    outlet_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    city_slug: str = Field(..., min_length=1)
    lat: float
    lng: float
    business_category: BusinessCategory
    service_mode: ServiceMode
    status: OutletStatus
    opened_year: Optional[int] = Field(default=None, ge=2000, le=2026)
    closed_year: Optional[int] = Field(default=None, ge=2000, le=2026)
    months_open: Optional[int] = Field(default=None, ge=0)
    osm_id: Optional[str] = None
    audit_tier: AuditTier = "pilot_benchmark_seed"
    verification_source: str = Field(..., min_length=1)
    notes: str = ""

    @model_validator(mode="after")
    def validate_outlet_record(self) -> "ValidationOutlet":
        self.outlet_id = self.outlet_id.strip()
        self.name = self.name.strip()
        self.city_slug = self.city_slug.strip().lower()
        if not self.outlet_id:
            raise ValueError("outlet_id must be a non-empty string.")
        if not self.name:
            raise ValueError("name must be a non-empty string.")
        if not self.city_slug:
            raise ValueError("city_slug must be a non-empty string.")

        if not (math.isfinite(self.lat) and math.isfinite(self.lng)):
            raise ValueError("Coordinates must be finite numeric values.")
        in_lat_bounds = INDIA_LAT_MIN <= self.lat <= INDIA_LAT_MAX
        in_lng_bounds = INDIA_LNG_MIN <= self.lng <= INDIA_LNG_MAX
        if not (in_lat_bounds and in_lng_bounds):
            raise ValueError(
                f"Coordinates (lat={self.lat}, lng={self.lng}) are outside India's "
                f"supported geofence (lat: {INDIA_LAT_MIN} to {INDIA_LAT_MAX}, "
                f"lng: {INDIA_LNG_MIN} to {INDIA_LNG_MAX})."
            )

        if self.status == "operating" and self.closed_year is not None:
            raise ValueError("closed_year must be None when status is 'operating'.")
        if (
            self.opened_year is not None
            and self.closed_year is not None
            and self.closed_year < self.opened_year
        ):
            raise ValueError("closed_year must be greater than or equal to opened_year.")
        return self


class DatasetSummary(BaseModel):
    """Aggregate provenance and survivorship-bias diagnostics for a validation dataset."""

    total_outlets: int
    operating_count: int
    closed_count: int
    closure_rate_pct: float
    by_city: Dict[str, Dict[str, int]]
    by_category: Dict[str, Dict[str, int]]
    by_audit_tier: Dict[str, int]
    survivorship_warnings: List[str]


class SelfExclusionResult(BaseModel):
    """Scrubbed POI buckets plus a full audit trail of excluded self-POIs."""

    filtered_pois: Dict[str, List[Dict[str, Any]]]
    excluded_count: int
    excluded_poi_ids: List[str]
    exclusion_reasons: List[str]
    exclusion_reason_counts: Dict[str, int] = Field(default_factory=dict)


class ModelBenchmarkMetrics(BaseModel):
    """Discrimination and top/bottom-k performance for one scoring model."""

    model_id: str
    label: str
    description: str
    roc_auc: Optional[float] = None
    pr_auc: Optional[float] = None
    top_20_survival_rate: float
    top_20_lift_vs_base: float
    bottom_20_closure_rate: float
    mean_operating: float
    mean_closed: float
    mean_gap: float
    cohens_d: float


class PairwiseComparison(BaseModel):
    """Paired bootstrap comparison of LVI against one naive baseline."""

    baseline_id: str
    baseline_label: str
    lvi_roc_auc: float
    baseline_roc_auc: float
    delta_roc_auc: float
    ci_95_low: float
    ci_95_high: float
    p_value_two_sided: float
    significant: bool
    verdict: Literal["outperforms", "underperforms", "inconclusive"]
    summary: str


class SliceBenchmark(BaseModel):
    """LVI vs. best naive baseline within one city, mode, or category slice."""

    slice_key: str
    sample_size: int
    operating_count: int
    closed_count: int
    lvi_roc_auc: float
    best_baseline_id: str
    best_baseline_roc_auc: float
    delta_vs_best_baseline: float


class LeakageAuditSummary(BaseModel):
    """Leave-one-out self-exclusion audit across every scored outlet."""

    total_outlets_scored: int
    outlets_with_self_excluded: int
    total_pois_excluded: int
    exclusions_by_reason: Dict[str, int]
    zero_leakage_enforced: bool


class OutletScoredRow(BaseModel):
    """Per-outlet LVI score and catchment diagnostics after self-exclusion."""

    outlet_id: str
    name: str
    city_slug: str
    business_category: BusinessCategory
    service_mode: ServiceMode
    status: OutletStatus
    lvi_score: float
    lvi_grade: str
    competitor_count: int
    anchor_count: int
    population_density_per_sqkm: int
    self_excluded_count: int
    audit_tier: AuditTier


class EvaluateCsvRequest(BaseModel):
    """Request body for running the validation benchmark on uploaded CSV text."""

    csv_content: str = Field(..., min_length=20, max_length=2_000_000)
    bootstraps: int = Field(default=500, ge=100, le=2000)
    seed: int = 42
    include_rows: bool = False


class ValidationReport(BaseModel):
    """Full leave-one-out backtest report comparing LVI against naive baselines."""

    dataset_summary: DatasetSummary
    base_survival_rate: float
    leakage_audit: LeakageAuditSummary
    models: List[ModelBenchmarkMetrics]
    comparisons_vs_lvi: List[PairwiseComparison]
    by_city: List[SliceBenchmark]
    by_service_mode: List[SliceBenchmark]
    by_category: List[SliceBenchmark]
    honest_verdict: str
    caveats: List[str]
    scored_outlets: List[OutletScoredRow]
