from fastapi import APIRouter

from app.models.schemas import UnitEconomicsRequest, UnitEconomicsResponse
from app.services.economics_service import simulate_unit_economics

router = APIRouter()


@router.post(
    "/api/v1/economics/simulate",
    response_model=UnitEconomicsResponse,
    tags=["Economics"],
)
def run_unit_economics_simulation(
    payload: UnitEconomicsRequest,
) -> UnitEconomicsResponse:
    """Simulate INR store lease viability, break-even daily orders, and 12-month ROI."""
    return simulate_unit_economics(payload)
