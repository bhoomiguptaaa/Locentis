from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.db.auth_project_store import get_project
from app.db.shortlist_store import (
    delete_saved_site,
    get_saved_sites_by_ids,
    list_saved_sites,
    save_site,
)
from app.models.auth_schemas import UserPublic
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
from app.services.auth_service import get_optional_current_user
from app.services.economics_service import simulate_unit_economics
from app.services.rate_limiter import require_ai_rate_limit

router = APIRouter()


def _assert_project_owned(
    project_id: Optional[str],
    current_user: Optional[UserPublic],
) -> None:
    if project_id is None:
        return
    if current_user is None or get_project(project_id, current_user.id) is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "project_not_found",
                "message": f"Project '{project_id}' was not found.",
            },
        )


@router.get(
    "/api/v1/shortlist",
    response_model=List[SavedSiteSummary],
    tags=["Shortlist"],
)
def get_shortlisted_sites(
    project_id: Optional[str] = Query(default=None),
    current_user: Optional[UserPublic] = Depends(get_optional_current_user),
) -> List[SavedSiteSummary]:
    """Return tenant-isolated candidate sites ordered newest-first."""
    _assert_project_owned(project_id, current_user)
    return list_saved_sites(
        user_id=current_user.id if current_user else None,
        project_id=project_id,
    )


@router.post(
    "/api/v1/shortlist",
    response_model=SavedSiteDetail,
    status_code=status.HTTP_201_CREATED,
    tags=["Shortlist"],
)
def create_shortlisted_site(
    payload: SaveSiteRequest,
    current_user: Optional[UserPublic] = Depends(get_optional_current_user),
) -> SavedSiteDetail:
    """Persist a scanned site scoped cleanly by user/project; auto-compute default ROI if omitted."""
    _assert_project_owned(payload.project_id, current_user)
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
        user_id=current_user.id if current_user else None,
        project_id=payload.project_id,
    )


@router.delete(
    "/api/v1/shortlist/{site_id}",
    tags=["Shortlist"],
)
def remove_shortlisted_site(
    site_id: str,
    current_user: Optional[UserPublic] = Depends(get_optional_current_user),
) -> Dict[str, object]:
    """Remove a tenant-scoped shortlisted site by ID, returning 404 if absent."""
    deleted = delete_saved_site(
        site_id,
        user_id=current_user.id if current_user else None,
    )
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
    current_user: Optional[UserPublic] = Depends(get_optional_current_user),
) -> CompareSitesResponse:
    """Compare 2-3 saved sites owned by the active tenant across LVI, INR ROI, and AI verdict."""
    sites = get_saved_sites_by_ids(
        payload.site_ids,
        user_id=current_user.id if current_user else None,
    )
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
