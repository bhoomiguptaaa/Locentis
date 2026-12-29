from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.models.schemas import BusinessCategory, ServiceMode

BudgetFit = Literal["within_budget", "stretch_budget", "over_budget", "no_budget_set"]
PilotCitySlug = Literal["lucknow", "jaipur"]


class HexScoreRecord(BaseModel):
    """Precomputed H3 hexagon viability, benchmark lease, and spatial driver record."""

    hex_id: str = Field(..., min_length=5, description="Valid H3 cell index string")
    city_slug: str = Field(..., min_length=2, description="Lowercase city slug (e.g. lucknow, jaipur)")
    business_category: BusinessCategory
    service_mode: ServiceMode
    resolution: int = Field(default=8, ge=0, le=15)
    center_lat: float = Field(..., ge=6.0, le=37.5)
    center_lng: float = Field(..., ge=68.0, le=97.5)
    boundary_geojson: Dict[str, Any] = Field(
        ...,
        description="GeoJSON Polygon with [lng, lat] coordinates and closed linear ring",
    )
    locality_label: str = Field(..., min_length=2)
    viability_score: float = Field(..., ge=0.0, le=100.0)
    grade: str
    confidence: str
    sub_scores: Dict[str, float] = Field(default_factory=dict)
    estimated_rent_low: float = Field(..., ge=0.0)
    estimated_rent_mid: float = Field(..., ge=0.0)
    estimated_rent_high: float = Field(..., ge=0.0)
    default_area_sqft: int = Field(..., gt=0)
    estimated_monthly_rent_inr: float = Field(..., ge=0.0)
    estimated_setup_capex_inr: float = Field(..., ge=0.0)
    competitor_count: int = Field(..., ge=0)
    anchor_count: int = Field(..., ge=0)
    complementary_count: int = Field(..., ge=0)
    population_density_per_sqkm: int = Field(..., ge=0)
    estimated_population: int = Field(..., ge=0)
    cluster_state: str
    agglomeration_bonus: float
    reasons: List[str] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)
    computed_at: str


class PrecomputeCitySummary(BaseModel):
    """Summary telemetry emitted after tessellating and scoring a pilot city H3 grid."""

    city_slug: str
    resolution: int
    hex_count: int
    categories_computed: List[str]
    total_records_stored: int
    duration_ms: float


class DiscoverySearchRequest(BaseModel):
    """Request payload for budget-aware Top-K area discovery across precomputed H3 hexes."""

    city_slug: PilotCitySlug
    business_category: BusinessCategory
    service_mode: Optional[ServiceMode] = None
    max_monthly_rent_inr: Optional[float] = Field(default=None, gt=0, le=5_000_000)
    max_setup_capex_inr: Optional[float] = Field(default=None, gt=0, le=50_000_000)
    area_sqft: Optional[int] = Field(default=None, ge=100, le=20_000)
    min_viability_score: Optional[float] = Field(default=None, ge=0, le=100)
    top_k: int = Field(default=10, ge=1, le=25)
    include_over_budget_fallback: bool = True


class DiscoveredArea(HexScoreRecord):
    """Ranked discovered H3 hex enriched with budget fit and INR unit-economics metrics."""

    rank: int
    effective_area_sqft: int
    effective_monthly_rent_inr: float
    budget_fit: BudgetFit
    rent_budget_utilization_pct: Optional[float] = None
    estimated_break_even_orders_day: float
    estimated_payback_months: Optional[float] = None
    financial_verdict: str


class DiscoverySearchResponse(BaseModel):
    """Ranked discovery response with budget summary and top viable micro-markets."""

    city_slug: str
    business_category: BusinessCategory
    service_mode: ServiceMode
    resolution: int
    total_hexes_evaluated: int
    hexes_within_budget: int
    budget_applied: Dict[str, Any] = Field(default_factory=dict)
    auto_precomputed: bool
    top_areas: List[DiscoveredArea] = Field(default_factory=list)
    summary: str


class HexGridFeatureCollection(BaseModel):
    """GeoJSON FeatureCollection of all city H3 hexes for Mapbox choropleth rendering."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    city_slug: str
    business_category: BusinessCategory
    service_mode: ServiceMode
    total_hexes: int
    score_min: float
    score_max: float
    auto_precomputed: bool
    features: List[Dict[str, Any]] = Field(default_factory=list)


class ShortlistHexRequest(BaseModel):
    """Request payload for directly shortlisting a discovered H3 hex without a map click."""

    hex_id: str = Field(..., min_length=5)
    city_slug: PilotCitySlug
    business_category: BusinessCategory
    service_mode: Optional[ServiceMode] = None
    label: Optional[str] = None
    notes: str = ""
    project_id: Optional[str] = Field(default=None, max_length=64)
    area_sqft: Optional[int] = Field(default=None, ge=100, le=20_000)
    user_rent_inr_sqft: Optional[float] = Field(default=None, gt=0, le=5000)


class DiscoveryCoverageCity(BaseModel):
    """Precomputation readiness metadata for a supported discovery hub."""

    city_slug: str
    city_name: str
    unique_hexes: int
    total_records: int
    resolution: int
    ready: bool


class DiscoveryCoverageResponse(BaseModel):
    """Summary of precomputed H3 discovery coverage across pilot Indian cities."""

    cities: List[DiscoveryCoverageCity] = Field(default_factory=list)
    total_precomputed_rows: int
