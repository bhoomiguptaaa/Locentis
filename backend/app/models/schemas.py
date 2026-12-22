import math
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

INDIA_LAT_MIN = 6.0
INDIA_LAT_MAX = 37.5
INDIA_LNG_MIN = 68.0
INDIA_LNG_MAX = 97.5

BusinessCategory = Literal[
    "cafe_fnb",
    "retail",
    "tech_coworking",
    "health_wellness",
    "quick_commerce",
]

POIBucket = Literal["competitors", "demand_anchors", "complementary"]
CompassQuadrant = Literal["NE", "NW", "SE", "SW"]
ConfidenceLevel = Literal["high", "medium", "low"]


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


class SiteRescoreRequest(SiteScanRequest):
    """Request payload for instantaneously rescoring cached or client-supplied POIs."""

    weights: ScoringWeights
    pois: Optional[POIBuckets] = None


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
    """Model-derived Indian commercial rent benchmark range in INR/sq.ft/mo."""

    min: int
    mid: int
    max: int
    currency: str = "INR"
    unit: str = "₹/sq.ft/mo"
    city_tier: str
    is_model_estimate: bool = True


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


class SiteScanResponse(BaseModel):
    """Structured response returned by POST /api/v1/spatial/scan."""

    location: LocationSummary
    radius_m: int
    business_category: BusinessCategory
    cache_hit: bool
    data_source: str
    counts: POICounts
    pois: POIBuckets


class SiteAnalyzeResponse(SiteScanResponse):
    """Structured response returned by POST /api/v1/spatial/analyze and /rescore."""

    scoring: ScoringResult


class HealthResponse(BaseModel):
    """Service liveness metadata returned by GET /api/health."""

    status: str
    service: str
    region: str
    version: str
