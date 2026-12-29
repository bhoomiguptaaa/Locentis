from __future__ import annotations

import math
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

INDIA_LAT_MIN = 6.0
INDIA_LAT_MAX = 37.5
INDIA_LNG_MIN = 68.0
INDIA_LNG_MAX = 97.5

BusinessCategory = Literal[
    "cafe_fnb",
    "cloud_kitchen",
    "retail",
    "tech_coworking",
    "health_wellness",
    "quick_commerce",
]

POIBucket = Literal["competitors", "demand_anchors", "complementary"]
CompassQuadrant = Literal["NE", "NW", "SE", "SW"]
ConfidenceLevel = Literal["high", "medium", "low"]
AiSource = Literal["live-gemini", "deterministic-analyst"]
RentHealth = Literal["healthy", "tight", "high_risk"]
FinancialVerdict = Literal["VIABLE", "MARGINAL", "HIGH_RENT_RISK"]
CategoryMode = Literal["walk_in", "delivery"]
ServiceMode = Literal["walk_in", "delivery"]
ClusterState = Literal["underserved", "emerging_cluster", "optimal_hub", "oversaturated"]
DensityTier = Literal["very_high", "high", "moderate", "low"]


class CatchmentInfo(BaseModel):
    """Catchment geometry metadata for geodesic walk-in radius or delivery isochrone."""

    mode: ServiceMode
    radius_m: int
    travel_time_min: Optional[int] = None
    provider: str
    area_sqkm: float
    polygon: Optional[Dict[str, Any]] = None


class SiteScanRequest(BaseModel):
    """Request payload for scanning live OpenStreetMap POIs around an Indian site pin."""

    lat: float = Field(..., description="Latitude inside India (6.0 to 37.5)")
    lng: float = Field(..., description="Longitude inside India (68.0 to 97.5)")
    radius_m: int = Field(
        default=1000,
        ge=500,
        le=3000,
        description="Search radius in meters (500 to 3000)",
    )
    business_category: BusinessCategory = Field(
        ...,
        description="Target commercial category for competitor and complementary bucketing",
    )
    city_name: Optional[str] = Field(
        default=None,
        description="Optional Indian city context label",
    )
    service_mode: ServiceMode = Field(
        default="walk_in",
        description="Catchment model: circular 'walk_in' radius or road-network 'delivery' isochrone",
    )
    travel_time_min: int = Field(
        default=15,
        ge=5,
        le=30,
        description="Delivery travel-time isochrone minutes (5 to 30)",
    )

    @model_validator(mode="after")
    def validate_india_geofence(self) -> "SiteScanRequest":
        """Enforce strict mainland India bounding-box coordinates."""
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
        return self


class ScoringWeights(BaseModel):
    """Tunable factor weights for the Locentis Viability Index."""

    demand: float = Field(default=0.35, ge=0.0, le=1.0)
    competition: float = Field(default=0.30, ge=0.0, le=1.0)
    synergy: float = Field(default=0.20, ge=0.0, le=1.0)
    accessibility: float = Field(default=0.15, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_positive_sum(self) -> "ScoringWeights":
        total = self.demand + self.competition + self.synergy + self.accessibility
        if not math.isfinite(total) or total <= 0.0:
            raise ValueError("Scoring weights must sum to a positive number.")
        return self


class NormalizedPOI(BaseModel):
    """Normalized OpenStreetMap point of interest classified for location analysis."""

    id: str
    name: str
    bucket: POIBucket
    osm_type: str
    lat: float
    lng: float
    distance_m: float


class LocationSummary(BaseModel):
    """Target site coordinates and optional city name."""

    lat: float
    lng: float
    city_name: Optional[str] = None


class POICounts(BaseModel):
    """Bucketed and total POI counts returned by a spatial scan."""

    competitors: int
    demand_anchors: int
    complementary: int
    total: int


class POIBuckets(BaseModel):
    """Normalized POIs grouped into three strategic intelligence buckets."""

    competitors: List[NormalizedPOI]
    demand_anchors: List[NormalizedPOI]
    complementary: List[NormalizedPOI]


class SiteAnalyzeRequest(SiteScanRequest):
    """Request payload for scanning and scoring an Indian site pin."""

    weights: Optional[ScoringWeights] = None
    user_rent_inr_sqft: Optional[float] = Field(default=None, gt=0, le=5000)


class SiteRescoreRequest(SiteScanRequest):
    """Request payload for instantaneously rescoring cached or client-supplied POIs."""

    weights: ScoringWeights
    pois: Optional[POIBuckets] = None
    user_rent_inr_sqft: Optional[float] = Field(default=None, gt=0, le=5000)


class SubScores(BaseModel):
    """Normalized 0-100 factor sub-scores."""

    demand_pull: float
    competitive_headroom: float
    ecosystem_synergy: float
    accessibility: float


class FactorContributions(BaseModel):
    """Weighted point contributions summing directly to viability_score."""

    demand: float
    competition: float
    synergy: float
    accessibility: float


class FactorBreakdown(BaseModel):
    """Full explainability breakdown for the Locentis Viability Index."""

    sub_scores: SubScores
    normalized_weights: ScoringWeights
    contributions: FactorContributions
    cannibalization_count: int
    cannibalization_penalty: float


class QuadrantMetrics(BaseModel):
    """Directional POI counts and net opportunity index for one compass quadrant."""

    quadrant: CompassQuadrant
    competitors: int
    demand_anchors: int
    complementary: int
    net_opportunity_index: float


class RentEstimate(BaseModel):
    """Model-derived Indian commercial rent benchmark range or user-quoted rent in INR/sq.ft/mo."""

    min: int
    mid: int
    max: int
    currency: str = "INR"
    unit: str = "₹/sq.ft/mo"
    city_tier: str
    is_model_estimate: bool = True
    source: Literal["model_estimate", "user_quoted"] = "model_estimate"
    user_quoted_inr_sqft: Optional[float] = None
    effective_rent_inr_sqft: float
    delta_vs_estimate_pct: Optional[float] = None
    disclaimer: str = ""

    @model_validator(mode="before")
    @classmethod
    def _apply_rent_defaults(cls, data: Any) -> Any:
        """Backfill effective rent/source/disclaimer for legacy payloads."""
        if not isinstance(data, dict):
            return data
        payload = dict(data)
        mid = payload.get("mid")
        quoted = payload.get("user_quoted_inr_sqft")
        source = payload.get("source") or (
            "user_quoted" if quoted is not None else "model_estimate"
        )
        payload["source"] = source
        if payload.get("effective_rent_inr_sqft") is None:
            payload["effective_rent_inr_sqft"] = (
                float(quoted) if quoted is not None else float(mid)
            )
        if not payload.get("disclaimer"):
            if source == "user_quoted" and quoted is not None and mid is not None:
                payload["disclaimer"] = (
                    f"Using your quoted rent (₹{float(quoted):g}/sq.ft/mo) vs. "
                    f"₹{int(mid)}/sq.ft/mo model estimate."
                )
            else:
                payload["disclaimer"] = (
                    "Model estimate only — enter your actual quoted rent for accurate ROI."
                )
        if source == "user_quoted" and payload.get("delta_vs_estimate_pct") is None and quoted and mid:
            payload["delta_vs_estimate_pct"] = round(
                ((float(quoted) - float(mid)) / float(mid)) * 100.0, 1
            )
        if source == "user_quoted":
            payload.setdefault("is_model_estimate", False)
        return payload


class DecayLambdas(BaseModel):
    """Category-specific exponential distance-decay rates."""

    demand: float
    competition: float
    synergy: float


class AgglomerationConfig(BaseModel):
    """Category clustering lift and hyper-local cannibalization settings."""

    sweet_spot_min: int
    sweet_spot_max: int
    max_demand_lift: float
    cannibalization_radius_m: float
    cannibalization_per_poi: float
    max_cannibalization_penalty: float


class CategoryProfileSummary(BaseModel):
    """Public metadata describing the scoring profile applied to a site."""

    category: BusinessCategory
    label: str
    default_mode: CategoryMode
    decay_lambdas: DecayLambdas
    default_weights: ScoringWeights


class CategoryProfileDetail(CategoryProfileSummary):
    """Complete category scoring profile returned by GET /api/v1/spatial/category-profiles."""

    agglomeration: AgglomerationConfig
    rent_tier_factor: float
    population_demand_share: float = 0.20


class PopulationMetrics(BaseModel):
    """Catchment residential population & density derived from WorldPop or urban baseline."""

    estimated_population: int
    density_per_sqkm: int
    density_tier: DensityTier
    cells_sampled: int
    dataset_year: int = 2020
    source: str


class ClusterDynamics(BaseModel):
    """Explainable peer clustering vs. saturation metrics for a scanned catchment."""

    cluster_state: ClusterState
    competitor_count: int
    agglomeration_bonus: float
    cannibalization_penalty: float
    explanation: str


class ScoringResult(BaseModel):
    """Complete deterministic spatial viability, directional gap, and rent output."""

    viability_score: float
    grade: str
    confidence: ConfidenceLevel
    risk_flags: List[str]
    factor_breakdown: FactorBreakdown
    quadrants: Dict[CompassQuadrant, QuadrantMetrics]
    recommended_micro_direction: CompassQuadrant
    micro_direction_rationale: str
    estimated_rent_inr_sqft: RentEstimate
    category_profile: CategoryProfileSummary
    cluster_dynamics: ClusterDynamics
    population: Optional[PopulationMetrics] = None


class SiteScanResponse(BaseModel):
    """Structured response returned by POST /api/v1/spatial/scan."""

    location: LocationSummary
    radius_m: int
    business_category: BusinessCategory
    cache_hit: bool
    data_source: str
    counts: POICounts
    pois: POIBuckets
    catchment: Optional[CatchmentInfo] = None


class SiteAnalyzeResponse(SiteScanResponse):
    """Structured response returned by POST /api/v1/spatial/analyze and /rescore."""

    scoring: ScoringResult


class HealthResponse(BaseModel):
    """Service liveness metadata returned by GET /api/health."""

    status: str
    service: str
    region: str
    version: str
    storage_backend: Literal["postgis", "sqlite"]
    postgis_enabled: bool
    ingested_cities: Dict[str, int] = Field(default_factory=dict)


class PilotCityCoverage(BaseModel):
    """Ingestion readiness summary for a pilot Indian hub."""

    slug: str
    name: str
    state: str
    ingested_poi_count: int
    worldpop_cells: int = 0
    geofabrik_url: str
    ready: bool


class SpatialCoverageResponse(BaseModel):
    """Active storage backend and pilot city POI ingestion diagnostics."""

    storage_backend: Literal["postgis", "sqlite"]
    postgis_enabled: bool
    pilot_cities: List[PilotCityCoverage]


class AiStatusResponse(BaseModel):
    """AI configuration state without exposing API secrets."""

    configured: bool
    model: str


class RecommendedConcept(BaseModel):
    """Grounded business concept tailored to the scanned Indian site."""

    title: str
    target_audience: str
    positioning_why: str


class RoadmapPhase(BaseModel):
    """30-day execution block within the 90-day launch roadmap."""

    phase: str
    focus: str
    actions: List[str]


class AiMemoRequest(BaseModel):
    """Request payload for generating an investment-grade site memo."""

    site_analysis: SiteAnalyzeResponse


from app.models.geo_semantic_schemas import (  # noqa: E402
    FactLedger,
    GroundingAudit,
    VerifiedClaim,
)


class AiMemoResponse(BaseModel):
    """Structured investment-grade site memo grounded in live POIs and LVI scores."""

    executive_verdict: str
    micro_location_thesis: str
    strengths: List[str]
    risks: List[str]
    mitigation_strategies: List[str]
    recommended_concepts: List[RecommendedConcept]
    launch_roadmap_90d: List[RoadmapPhase]
    source: AiSource
    model: str
    verified_claims: List[VerifiedClaim] = Field(default_factory=list)
    fact_ledger: Optional[FactLedger] = None
    grounding_audit: Optional[GroundingAudit] = None


class AiChatMessage(BaseModel):
    """Single message turn in the Locentis spatial analyst conversation."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class AiChatRequest(BaseModel):
    """Request payload for grounded analyst Q&A on a scanned site."""

    site_analysis: SiteAnalyzeResponse
    question: str = Field(..., min_length=1)
    history: List[AiChatMessage] = Field(default_factory=list)


class AiChatResponse(BaseModel):
    """Grounded analyst chat reply with cited POIs or metrics."""

    reply: str
    citations: List[str]
    source: AiSource
    model: str
    verified_claims: List[VerifiedClaim] = Field(default_factory=list)
    fact_ledger: Optional[FactLedger] = None
    grounding_audit: Optional[GroundingAudit] = None


class UnitEconomicsRequest(BaseModel):
    """Request payload for simulating Indian store unit economics and payback ROI."""

    business_category: BusinessCategory
    rent_per_sqft_inr: float = Field(..., gt=0, le=5000)
    area_sqft: Optional[int] = Field(default=None, ge=100, le=20000)
    avg_ticket_inr: Optional[float] = Field(default=None, gt=0, le=100000)
    gross_margin_pct: Optional[float] = Field(default=None, gt=0, le=99)
    monthly_fixed_opex_inr: Optional[float] = Field(default=None, ge=0, le=50000000)
    setup_capex_inr: Optional[float] = Field(default=None, ge=0, le=200000000)
    viability_score: float = Field(default=65.0, ge=0.0, le=100.0)
    demand_pull: float = Field(default=65.0, ge=0.0, le=100.0)
    competitive_headroom: float = Field(default=65.0, ge=0.0, le=100.0)


class UnitEconomicsInputs(BaseModel):
    """Resolved input assumptions used for the unit-economics simulation."""

    business_category: BusinessCategory
    rent_per_sqft_inr: float
    area_sqft: int
    avg_ticket_inr: float
    gross_margin_pct: float
    monthly_fixed_opex_inr: float
    setup_capex_inr: float
    viability_score: float
    demand_pull: float
    competitive_headroom: float


class ScenarioProjection(BaseModel):
    """Projected monthly financials and payback metrics for one demand scenario."""

    name: Literal["conservative", "base", "optimistic"]
    projected_daily_orders: float
    monthly_revenue_inr: float
    monthly_gross_profit_inr: float
    monthly_net_profit_inr: float
    rent_to_revenue_pct: float
    rent_health: RentHealth
    payback_months: Optional[float] = None


class CashflowPoint(BaseModel):
    """Single monthly point along the 12-month Base cumulative cash-flow curve."""

    month: int
    label: str
    monthly_net_inr: float
    cumulative_net_inr: float


class UnitEconomicsResponse(BaseModel):
    """Complete unit-economics, break-even, scenario stress-test, and cashflow payload."""

    inputs: UnitEconomicsInputs
    monthly_rent_inr: float
    total_monthly_fixed_cost_inr: float
    contribution_margin_per_order_inr: float
    break_even_orders_per_day: float
    break_even_monthly_revenue_inr: float
    scenarios: Dict[Literal["conservative", "base", "optimistic"], ScenarioProjection]
    cashflow_12m: List[CashflowPoint]
    financial_verdict: FinancialVerdict
    verdict_reason: str


class SaveSiteRequest(BaseModel):
    """Request payload to persist a scanned Indian site into the shortlist."""

    label: str = Field(..., min_length=1, max_length=120)
    notes: str = Field(default="", max_length=500)
    project_id: Optional[str] = Field(default=None, max_length=64)
    site_analysis: SiteAnalyzeResponse
    unit_economics: Optional[UnitEconomicsResponse] = None


class SavedSiteSummary(BaseModel):
    """Lightweight summary row for saved shortlisted sites."""

    id: str
    user_id: Optional[str] = None
    project_id: Optional[str] = None
    label: str
    city_name: str
    lat: float
    lng: float
    radius_m: int
    business_category: BusinessCategory
    viability_score: float
    grade: str
    estimated_rent_mid: float
    break_even_orders_day: float
    payback_months: Optional[float] = None
    notes: str = ""
    created_at: str


class SavedSiteDetail(SavedSiteSummary):
    """Full persisted site payload including spatial POIs, scoring, and unit economics."""

    site_analysis: SiteAnalyzeResponse
    unit_economics: UnitEconomicsResponse


class CompareSitesRequest(BaseModel):
    """Request payload selecting 2 to 3 unique shortlisted sites for comparison."""

    site_ids: List[str] = Field(..., min_length=2, max_length=3)

    @model_validator(mode="after")
    def validate_unique_site_ids(self) -> "CompareSitesRequest":
        cleaned = [sid.strip() for sid in self.site_ids if sid.strip()]
        if len(cleaned) != len(self.site_ids):
            raise ValueError("All site_ids must be non-empty strings.")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("site_ids must be unique for comparison.")
        self.site_ids = cleaned
        return self


class MetricWinners(BaseModel):
    """Deterministic winning site IDs across key spatial and financial dimensions."""

    highest_viability_id: str
    strongest_demand_id: str
    lowest_competition_pressure_id: str
    lowest_rent_id: str
    fastest_payback_id: Optional[str] = None


class SiteTradeoff(BaseModel):
    """Per-site strategic positioning and primary risk summary."""

    site_id: str
    label: str
    best_for: str
    key_risk: str


class AiComparisonVerdict(BaseModel):
    """Comparative executive recommendation across 2-3 shortlisted sites."""

    recommended_site_id: str
    headline: str
    comparison_summary: str
    site_tradeoffs: List[SiteTradeoff]
    decision_criteria: List[str]
    source: AiSource
    model: str


class CompareSitesResponse(BaseModel):
    """Full comparison payload returned by POST /api/v1/shortlist/compare."""

    sites: List[SavedSiteDetail]
    metric_winners: MetricWinners
    ai_verdict: AiComparisonVerdict
