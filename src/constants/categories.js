/**
 * Single source of truth for Locentis business categories, display labels,
 * and fallback Indian unit-economics defaults.
 */

export const BUSINESS_CATEGORIES = [
  { id: 'cafe_fnb', label: 'Cafes & F&B' },
  { id: 'cloud_kitchen', label: 'Cloud Kitchen' },
  { id: 'retail', label: 'Retail' },
  { id: 'tech_coworking', label: 'Tech & Coworking' },
  { id: 'health_wellness', label: 'Health & Wellness' },
  { id: 'quick_commerce', label: 'Quick Commerce' },
]

export const CATEGORY_LABELS = Object.fromEntries(
  BUSINESS_CATEGORIES.map(({ id, label }) => [id, label]),
)

export const FALLBACK_SCORING_WEIGHTS = {
  demand: 0.35,
  competition: 0.25,
  synergy: 0.22,
  accessibility: 0.18,
}

export const CATEGORY_ECONOMICS_PRESETS = {
  cafe_fnb: {
    area_sqft: 850,
    avg_ticket_inr: 320,
    gross_margin_pct: 65,
    monthly_fixed_opex_inr: 165000,
    setup_capex_inr: 2200000,
  },
  cloud_kitchen: {
    area_sqft: 350,
    avg_ticket_inr: 340,
    gross_margin_pct: 58,
    monthly_fixed_opex_inr: 115000,
    setup_capex_inr: 650000,
  },
  retail: {
    area_sqft: 1000,
    avg_ticket_inr: 1450,
    gross_margin_pct: 48,
    monthly_fixed_opex_inr: 145000,
    setup_capex_inr: 2400000,
  },
  tech_coworking: {
    area_sqft: 3200,
    avg_ticket_inr: 650,
    gross_margin_pct: 72,
    monthly_fixed_opex_inr: 260000,
    setup_capex_inr: 4200000,
  },
  health_wellness: {
    area_sqft: 1400,
    avg_ticket_inr: 950,
    gross_margin_pct: 68,
    monthly_fixed_opex_inr: 185000,
    setup_capex_inr: 3100000,
  },
  quick_commerce: {
    area_sqft: 1600,
    avg_ticket_inr: 420,
    gross_margin_pct: 28,
    monthly_fixed_opex_inr: 230000,
    setup_capex_inr: 2600000,
  },
}
