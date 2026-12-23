from __future__ import annotations

from typing import Dict, List, Tuple

from app.models.schemas import (
    CashflowPoint,
    FinancialVerdict,
    RentHealth,
    ScenarioProjection,
    UnitEconomicsInputs,
    UnitEconomicsRequest,
    UnitEconomicsResponse,
)

OPERATING_DAYS_PER_MONTH = 30.0
RAMP_UP_FACTORS: Tuple[float, ...] = (
    0.60,
    0.80,
    0.95,
    1.00,
    1.00,
    1.00,
    1.00,
    1.00,
    1.00,
    1.00,
    1.00,
    1.00,
)

# Realistic Indian urban unit-economics baselines per business_category
CATEGORY_ECONOMICS_DEFAULTS: Dict[str, Dict[str, float]] = {
    "cafe_fnb": {
        "area_sqft": 850,
        "avg_ticket_inr": 320.0,
        "gross_margin_pct": 65.0,
        "monthly_fixed_opex_inr": 165000.0,
        "setup_capex_inr": 2200000.0,
        "base_daily_orders_baseline": 95.0,
    },
    "cloud_kitchen": {
        "area_sqft": 350,
        "avg_ticket_inr": 340.0,
        "gross_margin_pct": 58.0,
        "monthly_fixed_opex_inr": 115000.0,
        "setup_capex_inr": 650000.0,
        "base_daily_orders_baseline": 110.0,
    },
    "retail": {
        "area_sqft": 1000,
        "avg_ticket_inr": 1450.0,
        "gross_margin_pct": 48.0,
        "monthly_fixed_opex_inr": 145000.0,
        "setup_capex_inr": 2400000.0,
        "base_daily_orders_baseline": 34.0,
    },
    "tech_coworking": {
        "area_sqft": 3200,
        "avg_ticket_inr": 650.0,
        "gross_margin_pct": 72.0,
        "monthly_fixed_opex_inr": 260000.0,
        "setup_capex_inr": 4200000.0,
        "base_daily_orders_baseline": 58.0,
    },
    "health_wellness": {
        "area_sqft": 1400,
        "avg_ticket_inr": 950.0,
        "gross_margin_pct": 68.0,
        "monthly_fixed_opex_inr": 185000.0,
        "setup_capex_inr": 3100000.0,
        "base_daily_orders_baseline": 36.0,
    },
    "quick_commerce": {
        "area_sqft": 1600,
        "avg_ticket_inr": 420.0,
        "gross_margin_pct": 28.0,
        "monthly_fixed_opex_inr": 230000.0,
        "setup_capex_inr": 2600000.0,
        "base_daily_orders_baseline": 220.0,
    },
}


def classify_rent_health(rent_to_revenue_pct: float) -> RentHealth:
    """Classify monthly lease burden relative to monthly revenue."""
    if rent_to_revenue_pct <= 15.0:
        return "healthy"
    if rent_to_revenue_pct <= 22.0:
        return "tight"
    return "high_risk"


def _build_scenario(
    name: str,
    daily_orders: float,
    avg_ticket_inr: float,
    gross_margin_pct: float,
    monthly_rent_inr: float,
    total_monthly_fixed_cost_inr: float,
    setup_capex_inr: float,
) -> ScenarioProjection:
    projected_daily = round(max(0.0, daily_orders), 1)
    monthly_revenue = round(projected_daily * OPERATING_DAYS_PER_MONTH * avg_ticket_inr, 2)
    monthly_gross_profit = round(monthly_revenue * (gross_margin_pct / 100.0), 2)
    monthly_net_profit = round(monthly_gross_profit - total_monthly_fixed_cost_inr, 2)

    if monthly_revenue > 0.0:
        rent_to_rev = round((monthly_rent_inr / monthly_revenue) * 100.0, 1)
    else:
        rent_to_rev = 100.0

    rent_health = classify_rent_health(rent_to_rev)
    payback = (
        round(setup_capex_inr / monthly_net_profit, 1)
        if monthly_net_profit > 0.0
        else None
    )

    return ScenarioProjection(
        name=name,  # type: ignore[arg-type]
        projected_daily_orders=projected_daily,
        monthly_revenue_inr=monthly_revenue,
        monthly_gross_profit_inr=monthly_gross_profit,
        monthly_net_profit_inr=monthly_net_profit,
        rent_to_revenue_pct=rent_to_rev,
        rent_health=rent_health,
        payback_months=payback,
    )


def _determine_verdict(
    base: ScenarioProjection,
    break_even_orders_per_day: float,
) -> Tuple[FinancialVerdict, str]:
    if base.monthly_net_profit_inr <= 0.0:
        return (
            "HIGH_RENT_RISK",
            (
                f"Base demand ({base.projected_daily_orders} orders/day) falls short of "
                f"break-even ({break_even_orders_per_day} orders/day), leaving monthly net "
                f"profit negative."
            ),
        )

    if base.rent_to_revenue_pct > 22.0 or (
        base.payback_months is not None and base.payback_months > 36.0
    ):
        return (
            "HIGH_RENT_RISK",
            (
                f"Rent consumes {base.rent_to_revenue_pct}% of Base revenue (>22% threshold) "
                f"with an extended {base.payback_months}-month capex payback."
            ),
        )

    if base.rent_to_revenue_pct > 15.0 or (
        base.payback_months is not None and base.payback_months > 18.0
    ):
        return (
            "MARGINAL",
            (
                f"Tight lease-to-revenue ratio ({base.rent_to_revenue_pct}%) yields a "
                f"{base.payback_months}-month payback; negotiate rent or boost average ticket."
            ),
        )

    return (
        "VIABLE",
        (
            f"Healthy {base.rent_to_revenue_pct}% rent-to-revenue ratio clears break-even "
            f"({break_even_orders_per_day}/day) with an estimated {base.payback_months}-month "
            f"capex payback."
        ),
    )


def simulate_unit_economics(req: UnitEconomicsRequest) -> UnitEconomicsResponse:
    """Run deterministic INR unit-economics, 3-scenario stress test, and 12m cashflow curve."""
    defaults = CATEGORY_ECONOMICS_DEFAULTS[req.business_category]

    area_sqft = int(req.area_sqft if req.area_sqft is not None else defaults["area_sqft"])
    avg_ticket_inr = float(
        req.avg_ticket_inr if req.avg_ticket_inr is not None else defaults["avg_ticket_inr"]
    )
    gross_margin_pct = float(
        req.gross_margin_pct
        if req.gross_margin_pct is not None
        else defaults["gross_margin_pct"]
    )
    monthly_fixed_opex_inr = float(
        req.monthly_fixed_opex_inr
        if req.monthly_fixed_opex_inr is not None
        else defaults["monthly_fixed_opex_inr"]
    )
    setup_capex_inr = float(
        req.setup_capex_inr
        if req.setup_capex_inr is not None
        else defaults["setup_capex_inr"]
    )

    monthly_rent_inr = round(req.rent_per_sqft_inr * area_sqft, 2)
    total_monthly_fixed_cost_inr = round(monthly_rent_inr + monthly_fixed_opex_inr, 2)
    contribution_margin_per_order_inr = round(
        avg_ticket_inr * (gross_margin_pct / 100.0),
        2,
    )

    break_even_monthly_orders = (
        total_monthly_fixed_cost_inr / contribution_margin_per_order_inr
    )
    break_even_orders_per_day = round(
        break_even_monthly_orders / OPERATING_DAYS_PER_MONTH,
        1,
    )
    break_even_monthly_revenue_inr = round(
        break_even_monthly_orders * avg_ticket_inr,
        2,
    )

    # Spatial demand multiplier grounded in live LVI score, demand pull, and headroom
    spatial_factor = (
        0.55
        + 0.45 * (req.viability_score / 100.0)
        + 0.25 * (req.demand_pull / 100.0)
        + 0.15 * (req.competitive_headroom / 100.0)
    )
    base_daily_orders = defaults["base_daily_orders_baseline"] * spatial_factor

    scenario_multipliers = {
        "conservative": 0.75,
        "base": 1.00,
        "optimistic": 1.28,
    }
    scenarios: Dict[str, ScenarioProjection] = {
        name: _build_scenario(
            name=name,
            daily_orders=base_daily_orders * mult,
            avg_ticket_inr=avg_ticket_inr,
            gross_margin_pct=gross_margin_pct,
            monthly_rent_inr=monthly_rent_inr,
            total_monthly_fixed_cost_inr=total_monthly_fixed_cost_inr,
            setup_capex_inr=setup_capex_inr,
        )
        for name, mult in scenario_multipliers.items()
    }

    base_scenario = scenarios["base"]
    cumulative = -setup_capex_inr
    cashflow_12m: List[CashflowPoint] = []
    for month_idx, ramp in enumerate(RAMP_UP_FACTORS, start=1):
        ramp_gross_profit = base_scenario.monthly_gross_profit_inr * ramp
        month_net = ramp_gross_profit - total_monthly_fixed_cost_inr
        cumulative += month_net
        cashflow_12m.append(
            CashflowPoint(
                month=month_idx,
                label=f"M{month_idx}",
                monthly_net_inr=round(month_net, 2),
                cumulative_net_inr=round(cumulative, 2),
            )
        )

    verdict, verdict_reason = _determine_verdict(
        base=base_scenario,
        break_even_orders_per_day=break_even_orders_per_day,
    )

    return UnitEconomicsResponse(
        inputs=UnitEconomicsInputs(
            business_category=req.business_category,
            rent_per_sqft_inr=req.rent_per_sqft_inr,
            area_sqft=area_sqft,
            avg_ticket_inr=avg_ticket_inr,
            gross_margin_pct=gross_margin_pct,
            monthly_fixed_opex_inr=monthly_fixed_opex_inr,
            setup_capex_inr=setup_capex_inr,
            viability_score=req.viability_score,
            demand_pull=req.demand_pull,
            competitive_headroom=req.competitive_headroom,
        ),
        monthly_rent_inr=monthly_rent_inr,
        total_monthly_fixed_cost_inr=total_monthly_fixed_cost_inr,
        contribution_margin_per_order_inr=contribution_margin_per_order_inr,
        break_even_orders_per_day=break_even_orders_per_day,
        break_even_monthly_revenue_inr=break_even_monthly_revenue_inr,
        scenarios=scenarios,  # type: ignore[arg-type]
        cashflow_12m=cashflow_12m,
        financial_verdict=verdict,
        verdict_reason=verdict_reason,
    )
