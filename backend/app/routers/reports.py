from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.db.auth_project_store import get_project
from app.db.shortlist_store import get_saved_sites_by_ids, list_saved_sites
from app.models.auth_schemas import ProjectSummary, UserPublic
from app.models.report_schemas import ProjectPdfReportRequest, SitePdfReportRequest
from app.services.auth_service import get_optional_current_user
from app.services.pdf_report_service import generate_project_pdf, generate_site_pdf

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"])

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: Optional[str], fallback: str = "report") -> str:
    cleaned = _SLUG_CLEAN_RE.sub("_", (value or "").strip().lower()).strip("_")
    return (cleaned[:48] if cleaned else fallback).strip("_") or fallback


@router.post(
    "/site-pdf",
    response_class=Response,
)
def export_site_pdf_report(payload: SitePdfReportRequest) -> Response:
    """Generate and stream an executive A4 PDF brief for a single scanned Indian site."""
    pdf_bytes = generate_site_pdf(payload)
    base_name = payload.label or payload.site_analysis.location.city_name or "site"
    slug = _slugify(base_name, fallback="site")
    filename = f"locentis_site_brief_{slug}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.post(
    "/project-pdf",
    response_class=Response,
)
def export_project_pdf_report(
    payload: ProjectPdfReportRequest,
    current_user: Optional[UserPublic] = Depends(get_optional_current_user),
) -> Response:
    """Generate and stream a multi-site executive shortlist PDF scoped cleanly by tenant."""
    user_id = current_user.id if current_user is not None else None
    project: Optional[ProjectSummary] = None

    if payload.project_id:
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required to export a saved project report.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        project = get_project(project_id=payload.project_id, user_id=current_user.id)
        if project is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "error": "project_not_found",
                    "message": f"Project '{payload.project_id}' was not found.",
                },
            )
        summaries = list_saved_sites(
            user_id=current_user.id,
            project_id=payload.project_id,
        )
        sites = get_saved_sites_by_ids(
            [s.id for s in summaries],
            user_id=current_user.id,
        )
        resolved_title = (payload.title or "").strip() or project.name
    elif payload.site_ids:
        sites = get_saved_sites_by_ids(payload.site_ids, user_id=user_id)
        resolved_title = (payload.title or "").strip() or "Selected Shortlist Sites"
    else:
        summaries = list_saved_sites(user_id=user_id)
        sites = get_saved_sites_by_ids(
            [s.id for s in summaries],
            user_id=user_id,
        )
        resolved_title = (payload.title or "").strip() or "Saved Sites Shortlist"

    if not sites:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No saved sites available to include in PDF report.",
        )

    pdf_bytes = generate_project_pdf(
        title=resolved_title,
        sites=sites,
        project=project,
    )
    slug = _slugify(resolved_title, fallback="shortlist")
    filename = f"locentis_project_report_{slug}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
