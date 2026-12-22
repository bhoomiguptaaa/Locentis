from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.schemas import (
    AiChatRequest,
    AiChatResponse,
    AiMemoRequest,
    AiMemoResponse,
    AiStatusResponse,
)
from app.services.ai_analyst_service import (
    chat_with_spatial_analyst,
    generate_investment_memo,
    get_ai_status,
)
from app.services.rate_limiter import require_ai_rate_limit

router = APIRouter()


@router.get("/api/v1/ai/status", response_model=AiStatusResponse, tags=["AI"])
def ai_status() -> AiStatusResponse:
    """Return whether a Gemini API key is configured and the active model name."""
    return get_ai_status()


@router.post(
    "/api/v1/ai/investment-memo",
    response_model=AiMemoResponse,
    dependencies=[Depends(require_ai_rate_limit)],
    tags=["AI"],
)
async def create_investment_memo(payload: AiMemoRequest) -> AiMemoResponse:
    """Generate an investment-grade site memo grounded in live OSM POIs and LVI scores."""
    return await generate_investment_memo(payload.site_analysis)


@router.post(
    "/api/v1/ai/chat",
    response_model=AiChatResponse,
    dependencies=[Depends(require_ai_rate_limit)],
    tags=["AI"],
)
async def ask_spatial_analyst(payload: AiChatRequest) -> AiChatResponse:
    """Answer site-selection questions grounded in scanned POIs and LVI metrics."""
    return await chat_with_spatial_analyst(
        site_analysis=payload.site_analysis,
        question=payload.question,
        history=payload.history,
    )
