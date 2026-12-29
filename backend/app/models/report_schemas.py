from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from app.models.schemas import (
    AiMemoResponse,
    SiteAnalyzeResponse,
    UnitEconomicsResponse,
)


class SitePdfReportRequest(BaseModel):
    """Payload to generate an executive PDF brief for a single scanned Indian site."""

    site_analysis: SiteAnalyzeResponse
    economics: Optional[UnitEconomicsResponse] = None
    memo: Optional[AiMemoResponse] = None
    label: Optional[str] = Field(default=None, max_length=120)
    project_name: Optional[str] = Field(default=None, max_length=120)


class ProjectPdfReportRequest(BaseModel):
    """Payload to generate a multi-site executive shortlist PDF for a project or tenant."""

    project_id: Optional[str] = Field(default=None, max_length=64)
    site_ids: Optional[List[str]] = None
    title: Optional[str] = Field(default=None, max_length=120)
