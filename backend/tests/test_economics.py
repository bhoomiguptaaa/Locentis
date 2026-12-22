import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.models.schemas import UnitEconomicsRequest  # noqa: E402
from app.services.economics_service import simulate_unit_economics  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "econ_test.db"))
    with TestClient(app) as test_client:
        yield test_client


def test_exact_break_even_and_rent_ratio_math():
    result = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category="cafe_fnb",
            rent_per_sqft_inr=100.0,
            area_sqft=1000,
            avg_ticket_inr=300.0,
            gross_margin_pct=50.0,
            monthly_fixed_opex_inr=170000.0,
            setup_capex_inr=1800000.0,
            viability_score=70.0,
            demand_pull=70.0,
            competitive_headroom=70.0,
        )
    )

    # monthly_rent = 100 * 1000 = 100,000
    assert result.monthly_rent_inr == 100000.0
    # total_fixed = 100,000 + 170,000 = 270,000
    assert result.total_monthly_fixed_cost_inr == 270000.0
    # contribution/order = 300 * 0.50 = 150
    assert result.contribution_margin_per_order_inr == 150.0
    # break_even_orders_per_day = (270,000 / 150) / 30 = 60.0
    assert result.break_even_orders_per_day == 60.0
    # break_even_monthly_revenue = 1800 * 300 = 540,000
    assert result.break_even_monthly_revenue_inr == 540000.0

    base = result.scenarios["base"]
    expected_rent_pct = round((100000.0 / base.monthly_revenue_inr) * 100.0, 1)
    assert base.rent_to_revenue_pct == expected_rent_pct
    assert len(result.cashflow_12m) == 12


def test_higher_rent_increases_break_even_and_worsens_payback_and_verdict():
    affordable = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category="cafe_fnb",
            rent_per_sqft_inr=90.0,
            area_sqft=850,
            viability_score=80.0,
            demand_pull=85.0,
            competitive_headroom=75.0,
        )
    )

    expensive = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category="cafe_fnb",
            rent_per_sqft_inr=280.0,
            area_sqft=850,
            viability_score=80.0,
            demand_pull=85.0,
            competitive_headroom=75.0,
        )
    )

    assert expensive.break_even_orders_per_day > affordable.break_even_orders_per_day
    assert affordable.financial_verdict == "VIABLE"
    assert expensive.financial_verdict in {"MARGINAL", "HIGH_RENT_RISK"}
    if expensive.scenarios["base"].payback_months is not None:
        assert (
            expensive.scenarios["base"].payback_months
            > affordable.scenarios["base"].payback_months
        )


def test_higher_viability_and_demand_lift_projected_daily_orders():
    low_site = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category="retail",
            rent_per_sqft_inr=100.0,
            viability_score=35.0,
            demand_pull=30.0,
            competitive_headroom=50.0,
        )
    )

    strong_site = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category="retail",
            rent_per_sqft_inr=100.0,
            viability_score=88.0,
            demand_pull=92.0,
            competitive_headroom=75.0,
        )
    )

    assert (
        strong_site.scenarios["base"].projected_daily_orders
        > low_site.scenarios["base"].projected_daily_orders
    )
    assert (
        strong_site.scenarios["optimistic"].projected_daily_orders
        > strong_site.scenarios["base"].projected_daily_orders
        > strong_site.scenarios["conservative"].projected_daily_orders
    )


def test_unprofitable_extreme_rent_returns_null_payback_and_high_rent_risk():
    extreme = simulate_unit_economics(
        UnitEconomicsRequest(
            business_category="quick_commerce",
            rent_per_sqft_inr=1200.0,
            area_sqft=2000,
            viability_score=50.0,
            demand_pull=50.0,
            competitive_headroom=40.0,
        )
    )

    assert extreme.scenarios["base"].monthly_net_profit_inr < 0.0
    assert extreme.scenarios["base"].payback_months is None
    assert extreme.scenarios["base"].rent_health == "high_risk"
    assert extreme.financial_verdict == "HIGH_RENT_RISK"


def test_economics_simulate_api_endpoint(client: TestClient):
    resp = client.post(
        "/api/v1/economics/simulate",
        json={
            "business_category": "cafe_fnb",
            "rent_per_sqft_inr": 135,
            "viability_score": 76.5,
            "demand_pull": 82.0,
            "competitive_headroom": 65.0,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["inputs"]["area_sqft"] == 850
    assert body["monthly_rent_inr"] == 135 * 850
    assert len(body["cashflow_12m"]) == 12
    # Month 1 starts with ramp-up (60%) from -setup_capex_inr
    assert body["cashflow_12m"][0]["cumulative_net_inr"] < 0
    assert set(body["scenarios"].keys()) == {"conservative", "base", "optimistic"}

    invalid_resp = client.post(
        "/api/v1/economics/simulate",
        json={"business_category": "cafe_fnb", "rent_per_sqft_inr": 0},
    )
    assert invalid_resp.status_code == 422
