from __future__ import annotations

from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, status

from app.db.shortlist_store import (
    delete_saved_site,
    get_saved_sites_by_ids,
    list_saved_sites,
    save_site,
)
from app.models.schemas import (
    CompareSitesRequest,
    CompareSitesResponse,
    SavedSiteDetail,
    SavedSiteSummary,
    SaveSiteRequest,
    UnitEconomicsRequest,
)
from app.services.ai_analyst_service import (
    compare_saved_sites,
    compute_metric_winners,
)
from app.services.economics_service import simulate_unit_economics
from app.services.rate_limiter import require_ai_rate_limit

router = APIRouter()


@router.get(
    "/api/v1/shortlist",
    response_model=List[SavedSiteSummary],
    tags=["Shortlist"],
)
def get_shortlisted_sites() -> List[SavedSiteSummary]:
    """Return all saved candidate sites ordered newest-first."""
    return list_saved_sites()


@router.post(
    "/api/v1/shortlist",
    response_model=SavedSiteDetail,
    status_code=status.HTTP_201_CREATED,
    tags=["Shortlist"],
)
def create_shortlisted_site(payload: SaveSiteRequest) -> SavedSiteDetail:
    """Persist a scanned site into SQLite; auto-compute default INR ROI if omitted."""
    unit_economics = payload.unit_economics
    if unit_economics is None:
        sub_scores = payload.site_analysis.scoring.factor_breakdown.sub_scores
        rent_estimate = payload.site_analysis.scoring.estimated_rent_inr_sqft
        effective_rent = (
            rent_estimate.effective_rent_inr_sqft
            if rent_estimate.effective_rent_inr_sqft is not None
            else rent_estimate.mid
        )
        unit_economics = simulate_unit_economics(
            UnitEconomicsRequest(
                business_category=payload.site_analysis.business_category,
                rent_per_sqft_inr=float(effective_rent),
                viability_score=payload.site_analysis.scoring.viability_score,
                demand_pull=sub_scores.demand_pull,
                competitive_headroom=sub_scores.competitive_headroom,
            )
        )

    return save_site(
        label=payload.label,
        site_analysis=payload.site_analysis,
        unit_economics=unit_economics,
        notes=payload.notes,
    )


@router.delete(
    "/api/v1/shortlist/{site_id}",
    tags=["Shortlist"],
)
def remove_shortlisted_site(site_id: str) -> Dict[str, object]:
    """Remove a shortlisted site by ID, returning 404 if absent."""
    deleted = delete_saved_site(site_id)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "site_not_found",
                "message": f"Shortlisted site '{site_id}' was not found.",
            },
        )
    return {"deleted": True, "id": site_id}


@router.post(
    "/api/v1/shortlist/compare",
    response_model=CompareSitesResponse,
    dependencies=[Depends(require_ai_rate_limit)],
    tags=["Shortlist"],
)
async def compare_shortlisted_sites(
    payload: CompareSitesRequest,
) -> CompareSitesResponse:
    """Compare 2-3 saved sites across spatial LVI metrics, INR economics, and AI verdict."""
    sites = get_saved_sites_by_ids(payload.site_ids)
    found_ids = {s.id for s in sites}
    missing = [sid for sid in payload.site_ids if sid not in found_ids]
    if missing:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "site_not_found",
                "message": f"Missing shortlisted site ID(s): {', '.join(missing)}",
            },
        )

    winners = compute_metric_winners(sites)
    verdict = await compare_saved_sites(sites)

    return CompareSitesResponse(
        sites=sites,
        metric_winners=winners,
        ai_verdict=verdict,
    )
