from __future__ import annotations

import threading
from typing import List, Optional

from fastapi import APIRouter, Query

from app.models.geo_semantic_schemas import (
    FactRetrievalRequest,
    FactRetrievalResponse,
    GeoEvalReport,
    LocalPolicyDocument,
)
from app.models.schemas import BusinessCategory
from app.services.geo_retriever import (
    build_fact_ledger,
    load_local_documents,
    retrieve_relevant_facts,
)

router = APIRouter()

_EVAL_CACHE_LOCK = threading.Lock()
_EVAL_REPORT_CACHE: Optional[GeoEvalReport] = None


def reset_geo_eval_report_cache() -> None:
    """Clear the cached 30-question Geo-Semantic Eval report (for tests)."""
    global _EVAL_REPORT_CACHE
    with _EVAL_CACHE_LOCK:
        _EVAL_REPORT_CACHE = None


@router.post(
    "/api/v1/geo/facts",
    response_model=FactRetrievalResponse,
    tags=["Geo-Semantic"],
)
def inspect_compiled_facts(payload: FactRetrievalRequest) -> FactRetrievalResponse:
    """Compile atomic geo-semantic facts + local policy docs and rank for memo/chat."""
    ledger = build_fact_ledger(
        payload.site_analysis,
        query=payload.query,
    )
    selected_facts = retrieve_relevant_facts(
        ledger,
        query=payload.query,
        intent=payload.intent,
        max_facts=payload.max_facts,
    )
    return FactRetrievalResponse(
        ledger=ledger,
        selected_fact_ids=[fact.fact_id for fact in selected_facts],
        selected_facts=selected_facts,
    )


@router.get(
    "/api/v1/geo/documents",
    response_model=List[LocalPolicyDocument],
    tags=["Geo-Semantic"],
)
def list_local_policy_documents(
    city_slug: Optional[str] = Query(
        default=None,
        description="Filter by city slug ('lucknow', 'jaipur', 'india')",
    ),
    business_category: Optional[BusinessCategory] = Query(
        default=None,
        description="Filter to documents applicable to a specific BusinessCategory",
    ),
) -> List[LocalPolicyDocument]:
    """List curated municipal zoning, rent-norm, and licensing digests."""
    docs = load_local_documents()
    if city_slug:
        target = city_slug.strip().lower()
        docs = [doc for doc in docs if doc.city_slug == target]
    if business_category:
        docs = [
            doc
            for doc in docs
            if "all" in doc.business_categories
            or business_category in doc.business_categories
        ]
    return docs


@router.get(
    "/api/v1/geo/eval-report",
    response_model=GeoEvalReport,
    tags=["Geo-Semantic"],
)
def get_geo_eval_report() -> GeoEvalReport:
    """Return cached 30-question Geo-Semantic grounding & hallucination eval report."""
    global _EVAL_REPORT_CACHE
    with _EVAL_CACHE_LOCK:
        if _EVAL_REPORT_CACHE is not None:
            return _EVAL_REPORT_CACHE

    from app.services.geo_eval_service import run_geo_semantic_eval

    report = run_geo_semantic_eval()
    with _EVAL_CACHE_LOCK:
        if _EVAL_REPORT_CACHE is None:
            _EVAL_REPORT_CACHE = report
        return _EVAL_REPORT_CACHE
