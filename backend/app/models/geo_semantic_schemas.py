from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from app.models.schemas import SiteAnalyzeResponse

EvidenceTargetType = Literal[
    "pin",
    "poi",
    "poi_group",
    "quadrant",
    "catchment",
    "document",
]

FactCategory = Literal[
    "score",
    "count",
    "distance",
    "rent",
    "population",
    "quadrant",
    "cluster",
    "risk",
    "catchment",
    "zoning_doc",
]

FactSourceType = Literal[
    "spatial_scan",
    "scoring_engine",
    "worldpop",
    "user_input",
    "local_document",
]

PolicyTopic = Literal[
    "zoning",
    "parking_frontage",
    "licensing",
    "delivery_ops",
    "heritage_restriction",
    "rent_norms",
]

ClaimStatus = Literal[
    "verified",
    "rejected_missing_citation",
    "rejected_unknown_fact_id",
    "rejected_ungrounded_number",
    "rejected_empty",
]

CompassQuadrantLiteral = Literal["NE", "NW", "SE", "SW"]
BusinessCategoryLiteral = Literal[
    "cafe_fnb",
    "cloud_kitchen",
    "retail",
    "tech_coworking",
    "health_wellness",
    "quick_commerce",
]
ServiceModeLiteral = Literal["walk_in", "delivery"]


class EvidenceAnchor(BaseModel):
    """Geometry and entity anchor linking a claim or fact to the interactive map."""

    target_type: EvidenceTargetType
    lat: Optional[float] = None
    lng: Optional[float] = None
    poi_ids: List[str] = Field(default_factory=list)
    quadrant: Optional[CompassQuadrantLiteral] = None
    label: Optional[str] = None


class GeoFact(BaseModel):
    """Deterministic, atomic, citation-ready fact emitted from a spatial scan or document."""

    fact_id: str
    category: FactCategory
    statement: str
    values: Dict[str, Any] = Field(default_factory=dict)
    numeric_tokens: List[float] = Field(default_factory=list)
    source_type: FactSourceType
    source_ref: str
    evidence: EvidenceAnchor


class LocalPolicyDocument(BaseModel):
    """Curated municipal zoning, lease-norm, or Indian licensing regulatory digest."""

    doc_id: str
    city_slug: str
    locality: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    radius_m: Optional[int] = None
    business_categories: List[str] = Field(default_factory=list)
    topic: PolicyTopic
    title: str
    summary: str
    key_rules: List[str] = Field(default_factory=list)
    authority: str
    provenance: Literal["pilot_regulatory_digest", "verified_municipal_order"] = (
        "pilot_regulatory_digest"
    )


class FactLedger(BaseModel):
    """Complete grounded fact ledger compiled for a scanned site and retrieved policies."""

    site_key: str
    city_name: str
    business_category: str
    service_mode: str
    facts: List[GeoFact] = Field(default_factory=list)
    retrieved_documents: List[LocalPolicyDocument] = Field(default_factory=list)


class VerifiedClaim(BaseModel):
    """Verified statement carrying its authorized fact IDs and resolved map anchors."""

    claim_id: str
    section: str
    text: str
    fact_ids: List[str] = Field(default_factory=list)
    evidence: List[EvidenceAnchor] = Field(default_factory=list)
    verified: bool = True
    status: ClaimStatus = "verified"


class RejectedClaim(BaseModel):
    """Statement rejected by the claim verifier during grounding validation."""

    section: str
    text: str
    cited_fact_ids: List[str] = Field(default_factory=list)
    reason: ClaimStatus
    unmatched_numbers: List[float] = Field(default_factory=list)
    detail: str


class GroundingAudit(BaseModel):
    """Traceability audit summarizing claim checks, citations, and rejections."""

    total_claims_checked: int
    verified_claims_count: int
    rejected_claims_count: int
    unsupported_claim_rate_pct: float
    retrieved_fact_ids: List[str] = Field(default_factory=list)
    cited_fact_ids: List[str] = Field(default_factory=list)
    rejected_claims: List[RejectedClaim] = Field(default_factory=list)


class EvalQuestionSpec(BaseModel):
    """Single fixed evaluation benchmark question across Lucknow/Jaipur pilot hubs."""

    question_id: str
    scenario_id: str
    city_slug: Literal["lucknow", "jaipur"]
    lat: float
    lng: float
    business_category: BusinessCategoryLiteral
    service_mode: ServiceModeLiteral
    user_rent_inr_sqft: Optional[float] = None
    topic: str
    question: str
    expected_fact_prefixes: List[str] = Field(default_factory=list)
    is_adversarial: bool = False


class EvalQuestionResult(BaseModel):
    """Evaluation outcome for one benchmark question."""

    question_id: str
    scenario_id: str
    topic: str
    is_adversarial: bool
    question: str
    reply: str
    cited_fact_ids: List[str] = Field(default_factory=list)
    expected_fact_hit: bool
    verified_claims_count: int
    rejected_claims_count: int
    escaped_unsupported_numbers: int
    passed: bool


class GeoEvalReport(BaseModel):
    """Full 30-question Geo-Semantic RAG grounding & synthetic stress-test report."""

    total_questions: int
    passed_questions: int
    pass_rate_pct: float
    total_claims_checked: int
    verified_claims_count: int
    rejected_claims_count: int
    unsupported_claim_rate_pct: float
    expected_fact_recall_pct: float
    adversarial_pass_rate_pct: float
    synthetic_hallucination_rejection_rate_pct: float
    by_topic: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    results: List[EvalQuestionResult] = Field(default_factory=list)


from app.models.schemas import SiteAnalyzeResponse  # noqa: E402


class FactRetrievalRequest(BaseModel):
    """Request payload for inspecting compiled facts and retrieved local policy docs."""

    site_analysis: SiteAnalyzeResponse
    query: str = ""
    intent: Literal["memo", "chat"] = "memo"
    max_facts: int = Field(default=24, ge=4, le=60)


class FactRetrievalResponse(BaseModel):
    """Full fact ledger plus the top query/intent-ranked facts."""

    ledger: FactLedger
    selected_fact_ids: List[str] = Field(default_factory=list)
    selected_facts: List[GeoFact] = Field(default_factory=list)
