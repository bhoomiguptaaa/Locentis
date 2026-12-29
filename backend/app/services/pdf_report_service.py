from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.models.auth_schemas import ProjectSummary
from app.models.report_schemas import SitePdfReportRequest
from app.models.schemas import (
    AiMemoResponse,
    SavedSiteDetail,
    SiteAnalyzeResponse,
    UnitEconomicsRequest,
    UnitEconomicsResponse,
)
from app.services.ai_analyst_service import CATEGORY_LABELS, _build_deterministic_memo
from app.services.economics_service import simulate_unit_economics

SLATE_900 = colors.HexColor("#0f172a")
SLATE_800 = colors.HexColor("#1e293b")
SLATE_600 = colors.HexColor("#475569")
SLATE_200 = colors.HexColor("#e2e8f0")
SLATE_100 = colors.HexColor("#f1f5f9")
SLATE_50 = colors.HexColor("#f8fafc")
EMERALD_700 = colors.HexColor("#047857")
EMERALD_50 = colors.HexColor("#ecfdf5")
AMBER_700 = colors.HexColor("#b45309")
AMBER_50 = colors.HexColor("#fffbeb")
ROSE_700 = colors.HexColor("#be123c")

ODBL_FOOTER_TEXT = (
    "Data © OpenStreetMap contributors (ODbL) - "
    "https://www.openstreetmap.org/copyright | Population: WorldPop | "
    "Locentis Geospatial Intelligence"
)

_MULTISPACE_RE = re.compile(r" {2,}")


def sanitize_pdf_text(text: Any) -> str:
    """Normalize Unicode glyphs unsupported by Helvetica and XML-escape for ReportLab."""
    raw = "" if text is None else str(text)
    cleaned = (
        raw.replace("₹", "Rs. ")
        .replace("•", "-")
        .replace("—", "-")
        .replace("–", "-")
        .replace("²", "2")
        .replace("°", " deg")
        .replace("“", '"')
        .replace("”", '"')
        .replace("‘", "'")
        .replace("’", "'")
        .replace("…", "...")
        .replace("×", "x")
        .replace("\u00a0", " ")
    )
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip()
    # Keep characters safe for built-in Latin-1/Helvetica PDF font encoding
    cleaned = cleaned.encode("latin-1", errors="replace").decode("latin-1")
    return xml_escape(cleaned)


def _format_inr(amount: float) -> str:
    rounded = int(round(float(amount)))
    return f"Rs. {rounded:,}"


def _format_num(value: float) -> str:
    val = float(value)
    return str(int(round(val))) if abs(val - round(val)) < 1e-6 else f"{val:g}"


def _draw_page_chrome(canvas: Any, doc: Any) -> None:
    """Render crisp top accent rule and mandatory ODbL attribution footer on every page."""
    canvas.saveState()
    page_w, _page_h = A4
    margin = 16 * mm

    canvas.setStrokeColor(SLATE_200)
    canvas.setLineWidth(0.75)
    canvas.line(margin, 15 * mm, page_w - margin, 15 * mm)

    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(SLATE_600)
    canvas.drawString(margin, 10.5 * mm, ODBL_FOOTER_TEXT)
    canvas.drawRightString(page_w - margin, 10.5 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _build_styles() -> Dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "banner_title": ParagraphStyle(
            "BannerTitle",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=colors.white,
            spaceAfter=2,
        ),
        "banner_sub": ParagraphStyle(
            "BannerSub",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            textColor=colors.HexColor("#cbd5e1"),
        ),
        "section": ParagraphStyle(
            "SectionHeading",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13.5,
            textColor=SLATE_900,
            spaceBefore=6,
            spaceAfter=4,
        ),
        "kpi_label": ParagraphStyle(
            "KpiLabel",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=9.5,
            textColor=SLATE_600,
            spaceAfter=2,
        ),
        "kpi_value": ParagraphStyle(
            "KpiValue",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=13.5,
            textColor=SLATE_900,
            spaceAfter=1,
        ),
        "kpi_meta": ParagraphStyle(
            "KpiMeta",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10,
            textColor=SLATE_600,
        ),
        "body": ParagraphStyle(
            "BodyTextClean",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=SLATE_800,
            spaceAfter=3,
        ),
        "bullet": ParagraphStyle(
            "BulletClean",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            leftIndent=8,
            textColor=SLATE_800,
            spaceAfter=2,
        ),
        "table_hdr": ParagraphStyle(
            "TableHeader",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=colors.white,
        ),
        "table_cell": ParagraphStyle(
            "TableCell",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=SLATE_800,
        ),
        "table_cell_bold": ParagraphStyle(
            "TableCellBold",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10.5,
            textColor=SLATE_900,
        ),
        "muted": ParagraphStyle(
            "MutedNote",
            parent=base["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=7.5,
            leading=10,
            textColor=SLATE_600,
            spaceAfter=3,
        ),
    }


def _compute_fallback_economics(site: SiteAnalyzeResponse) -> UnitEconomicsResponse:
    rent = site.scoring.estimated_rent_inr_sqft
    effective_rent = float(
        rent.effective_rent_inr_sqft
        if rent.effective_rent_inr_sqft is not None
        else rent.mid
    )
    sub = site.scoring.factor_breakdown.sub_scores
    return simulate_unit_economics(
        UnitEconomicsRequest(
            business_category=site.business_category,
            rent_per_sqft_inr=effective_rent,
            viability_score=site.scoring.viability_score,
            demand_pull=sub.demand_pull,
            competitive_headroom=sub.competitive_headroom,
        )
    )


def _format_cited_claims(
    memo: AiMemoResponse,
    section: str,
    fallback_items: Sequence[str],
) -> List[str]:
    section_claims = [c for c in memo.verified_claims if c.section == section]
    if section_claims:
        rendered: List[str] = []
        for claim in section_claims:
            cites = ", ".join(claim.fact_ids)
            text = claim.text.strip()
            rendered.append(f"{text} [{cites}]" if cites else text)
        return rendered
    return [item for item in fallback_items if item and item.strip()]


def generate_site_pdf(
    req: SitePdfReportRequest,
    *,
    page_compression: int = 1,
) -> bytes:
    """Generate an executive A4 PDF brief for a single scanned Indian site."""
    site = req.site_analysis
    economics = req.economics or _compute_fallback_economics(site)
    memo = req.memo or _build_deterministic_memo(site)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=21 * mm,
        pageCompression=page_compression,
        title="Locentis Executive Site Brief",
        author="Locentis Geospatial Intelligence",
    )

    styles = _build_styles()
    content_width = A4[0] - 32 * mm
    story: List[Any] = []

    city_label = (site.location.city_name or "Indian Market Site").strip()
    site_title = (req.label or "").strip() or f"{city_label} Target Pin"
    cat_label = CATEGORY_LABELS.get(site.business_category, site.business_category)
    catchment = site.catchment
    service_mode = catchment.mode if catchment is not None else "walk_in"
    mode_label = (
        f"Delivery ({catchment.travel_time_min or 15}-min Isochrone)"
        if service_mode == "delivery"
        else f"Walk-In ({site.radius_m}m Radius)"
    )
    utc_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    meta_parts = [
        f"Site: {site_title}",
        f"Coords: {site.location.lat:.4f}, {site.location.lng:.4f}",
        f"Category: {cat_label}",
        f"Mode: {mode_label}",
    ]
    if req.project_name and req.project_name.strip():
        meta_parts.append(f"Project: {req.project_name.strip()}")
    meta_parts.append(f"Generated: {utc_stamp}")

    banner_table = Table(
        [
            [
                Paragraph(
                    sanitize_pdf_text(
                        "LOCENTIS - SITE VIABILITY & UNIT ECONOMICS BRIEF"
                    ),
                    styles["banner_title"],
                )
            ],
            [
                Paragraph(
                    sanitize_pdf_text(" | ".join(meta_parts)),
                    styles["banner_sub"],
                )
            ],
        ],
        colWidths=[content_width],
    )
    banner_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_900),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
            ]
        )
    )
    story.append(banner_table)
    story.append(Spacer(1, 8))

    # 1. Executive KPI Grid (4 cards)
    scoring = site.scoring
    rent = scoring.estimated_rent_inr_sqft
    is_quoted = rent.source == "user_quoted" and rent.user_quoted_inr_sqft is not None
    rent_tag = "[User Quoted]" if is_quoted else "[Model Estimate]"
    rent_val = (
        float(rent.effective_rent_inr_sqft)
        if rent.effective_rent_inr_sqft is not None
        else float(rent.mid)
    )
    rent_range = f"Benchmark Rs. {rent.min}-{rent.max}/sq.ft ({rent.city_tier})"

    catchment_area = (
        float(catchment.area_sqkm)
        if catchment is not None
        else round(3.14159 * (site.radius_m / 1000.0) ** 2, 2)
    )
    catchment_primary = (
        f"Delivery {catchment.travel_time_min or 15} min"
        if service_mode == "delivery"
        else f"Walk-In {site.radius_m}m"
    )
    pop = scoring.population
    pop_total_txt = f"~{pop.estimated_population:,}" if pop else "N/A"
    pop_density_txt = (
        f"{pop.density_per_sqkm:,}/km2 ({pop.density_tier.replace('_', ' ').title()})"
        if pop
        else "Urban baseline"
    )

    col_w = content_width / 4.0
    kpi_table = Table(
        [
            [
                [
                    Paragraph("VIABILITY SCORE", styles["kpi_label"]),
                    Paragraph(
                        sanitize_pdf_text(
                            f"{scoring.viability_score:.1f} / 100 ({scoring.grade})"
                        ),
                        styles["kpi_value"],
                    ),
                    Paragraph(
                        sanitize_pdf_text(f"{scoring.confidence.title()} confidence"),
                        styles["kpi_meta"],
                    ),
                ],
                [
                    Paragraph("COMMERCIAL RENT", styles["kpi_label"]),
                    Paragraph(
                        sanitize_pdf_text(f"Rs. {_format_num(rent_val)}/sq.ft/mo"),
                        styles["kpi_value"],
                    ),
                    Paragraph(
                        sanitize_pdf_text(f"{rent_tag} {rent_range}"),
                        styles["kpi_meta"],
                    ),
                ],
                [
                    Paragraph("CATCHMENT", styles["kpi_label"]),
                    Paragraph(
                        sanitize_pdf_text(catchment_primary),
                        styles["kpi_value"],
                    ),
                    Paragraph(
                        sanitize_pdf_text(f"Area: {catchment_area:.2f} km2"),
                        styles["kpi_meta"],
                    ),
                ],
                [
                    Paragraph("WORLDPOP CATCHMENT", styles["kpi_label"]),
                    Paragraph(
                        sanitize_pdf_text(f"{pop_total_txt} residents"),
                        styles["kpi_value"],
                    ),
                    Paragraph(
                        sanitize_pdf_text(pop_density_txt),
                        styles["kpi_meta"],
                    ),
                ],
            ]
        ],
        colWidths=[col_w, col_w, col_w, col_w],
    )
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                ("BOX", (0, 0), (-1, -1), 0.75, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 8))

    # 2. Factor Breakdown & Cluster Dynamics Table
    story.append(
        Paragraph("Spatial Factor Breakdown & Cluster Dynamics", styles["section"])
    )
    fb = scoring.factor_breakdown
    sub = fb.sub_scores
    weights = fb.normalized_weights
    contrib = fb.contributions
    cd = scoring.cluster_dynamics

    factor_rows = [
        [
            Paragraph("Factor", styles["table_hdr"]),
            Paragraph("Sub-Score", styles["table_hdr"]),
            Paragraph("Weight", styles["table_hdr"]),
            Paragraph("Contribution", styles["table_hdr"]),
        ],
        [
            Paragraph("Demand Pull (OSM Anchors + WorldPop)", styles["table_cell"]),
            Paragraph(f"{sub.demand_pull:.1f} / 100", styles["table_cell"]),
            Paragraph(f"{weights.demand * 100:.0f}%", styles["table_cell"]),
            Paragraph(f"+{contrib.demand:.1f} pts", styles["table_cell_bold"]),
        ],
        [
            Paragraph("Competitive Headroom", styles["table_cell"]),
            Paragraph(f"{sub.competitive_headroom:.1f} / 100", styles["table_cell"]),
            Paragraph(f"{weights.competition * 100:.0f}%", styles["table_cell"]),
            Paragraph(f"+{contrib.competition:.1f} pts", styles["table_cell_bold"]),
        ],
        [
            Paragraph("Ecosystem Synergy", styles["table_cell"]),
            Paragraph(f"{sub.ecosystem_synergy:.1f} / 100", styles["table_cell"]),
            Paragraph(f"{weights.synergy * 100:.0f}%", styles["table_cell"]),
            Paragraph(f"+{contrib.synergy:.1f} pts", styles["table_cell_bold"]),
        ],
        [
            Paragraph("Accessibility & Balance", styles["table_cell"]),
            Paragraph(f"{sub.accessibility:.1f} / 100", styles["table_cell"]),
            Paragraph(f"{weights.accessibility * 100:.0f}%", styles["table_cell"]),
            Paragraph(f"+{contrib.accessibility:.1f} pts", styles["table_cell_bold"]),
        ],
    ]
    factor_tbl = Table(
        factor_rows,
        colWidths=[content_width * 0.48, content_width * 0.18, content_width * 0.14, content_width * 0.20],
    )
    factor_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE_800),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(factor_tbl)
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            sanitize_pdf_text(
                f"Cluster State: {cd.cluster_state.replace('_', ' ').title()} | "
                f"Agglomeration Bonus: +{cd.agglomeration_bonus:.1f} pts | "
                f"Cannibalization (<200m): -{fb.cannibalization_penalty:.1f} pts "
                f"({fb.cannibalization_count} direct peers) | "
                f"Best Quadrant: {scoring.recommended_micro_direction} "
                f"({scoring.micro_direction_rationale})"
            ),
            styles["body"],
        )
    )

    # 3. Unit Economics & ROI Snapshot
    story.append(Paragraph("Unit Economics & Lease ROI Snapshot (Base Case)", styles["section"]))
    base_s = economics.scenarios["base"]
    payback_txt = (
        f"{base_s.payback_months:.1f} months"
        if base_s.payback_months is not None
        else "Unprofitable (No Payback)"
    )
    econ_rows = [
        [
            Paragraph("Metric", styles["table_hdr"]),
            Paragraph("Value", styles["table_hdr"]),
            Paragraph("Metric", styles["table_hdr"]),
            Paragraph("Value", styles["table_hdr"]),
        ],
        [
            Paragraph("Assumed Footprint / Rent", styles["table_cell"]),
            Paragraph(
                sanitize_pdf_text(
                    f"{economics.inputs.area_sqft:,} sq.ft @ Rs. {_format_num(economics.inputs.rent_per_sqft_inr)}/sq.ft"
                ),
                styles["table_cell_bold"],
            ),
            Paragraph("Monthly Lease Cost", styles["table_cell"]),
            Paragraph(sanitize_pdf_text(_format_inr(economics.monthly_rent_inr)), styles["table_cell_bold"]),
        ],
        [
            Paragraph("Break-Even Orders / Day", styles["table_cell"]),
            Paragraph(f"{economics.break_even_orders_per_day:.1f} / day", styles["table_cell_bold"]),
            Paragraph("Base Projected Orders", styles["table_cell"]),
            Paragraph(f"{base_s.projected_daily_orders:.1f} / day", styles["table_cell_bold"]),
        ],
        [
            Paragraph("Base Monthly Revenue", styles["table_cell"]),
            Paragraph(sanitize_pdf_text(_format_inr(base_s.monthly_revenue_inr)), styles["table_cell_bold"]),
            Paragraph("Base Monthly EBITDA (Net)", styles["table_cell"]),
            Paragraph(sanitize_pdf_text(_format_inr(base_s.monthly_net_profit_inr)), styles["table_cell_bold"]),
        ],
        [
            Paragraph("Payback Period", styles["table_cell"]),
            Paragraph(sanitize_pdf_text(payback_txt), styles["table_cell_bold"]),
            Paragraph("Financial Verdict", styles["table_cell"]),
            Paragraph(
                sanitize_pdf_text(
                    f"{economics.financial_verdict} (Rent {base_s.rent_to_revenue_pct:.1f}% rev)"
                ),
                styles["table_cell_bold"],
            ),
        ],
    ]
    econ_tbl = Table(
        econ_rows,
        colWidths=[content_width * 0.24, content_width * 0.26, content_width * 0.24, content_width * 0.26],
    )
    econ_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE_800),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(econ_tbl)
    story.append(Spacer(1, 6))

    # 4. Grounded Geo-Semantic Memo & Local Zoning Notes
    story.append(
        Paragraph("Grounded Geo-Semantic Analysis & Local Zoning Notes", styles["section"])
    )
    audit = memo.grounding_audit
    if audit is not None:
        story.append(
            Paragraph(
                sanitize_pdf_text(
                    f"Grounding Audit: Verified Claims: {audit.verified_claims_count}/{audit.total_claims_checked} | "
                    f"Rejected: {audit.rejected_claims_count} | Engine: {memo.source} ({memo.model})"
                ),
                styles["muted"],
            )
        )

    for line in _format_cited_claims(
        memo, "executive_verdict", [memo.executive_verdict]
    ):
        story.append(
            Paragraph(
                sanitize_pdf_text(f"Executive Verdict: {line}"),
                styles["body"],
            )
        )
    for line in _format_cited_claims(
        memo, "micro_location_thesis", [memo.micro_location_thesis]
    ):
        story.append(
            Paragraph(
                sanitize_pdf_text(f"Micro-Location Thesis: {line}"),
                styles["body"],
            )
        )

    strength_lines = _format_cited_claims(memo, "strengths", memo.strengths)
    if strength_lines:
        story.append(Paragraph("Key Strengths:", styles["table_cell_bold"]))
        for item in strength_lines[:4]:
            story.append(Paragraph(sanitize_pdf_text(f"- {item}"), styles["bullet"]))

    risk_lines = _format_cited_claims(memo, "risks", memo.risks)
    if risk_lines:
        story.append(Paragraph("Key Risks:", styles["table_cell_bold"]))
        for item in risk_lines[:4]:
            story.append(Paragraph(sanitize_pdf_text(f"- {item}"), styles["bullet"]))

    docs = memo.fact_ledger.retrieved_documents if memo.fact_ledger else []
    if docs:
        story.append(Paragraph("Retrieved Local Zoning & Licensing Digests:", styles["table_cell_bold"]))
        for doc_item in docs[:4]:
            rule_txt = f" - {doc_item.key_rules[0]}" if doc_item.key_rules else ""
            story.append(
                Paragraph(
                    sanitize_pdf_text(
                        f"- [{doc_item.doc_id}] {doc_item.title} ({doc_item.authority}){rule_txt}"
                    ),
                    styles["bullet"],
                )
            )

    # 5. Nearby Competitors & Demand Anchors Table
    story.append(
        Paragraph("Key Nearby Competitors & Demand Anchors (Top 5 Each)", styles["section"])
    )
    top_comps = site.pois.competitors[:5]
    top_anchors = site.pois.demand_anchors[:5]
    max_rows = max(len(top_comps), len(top_anchors), 1)
    poi_rows = [
        [
            Paragraph("Nearest Competitors (Rivals)", styles["table_hdr"]),
            Paragraph("Dist.", styles["table_hdr"]),
            Paragraph("Nearest Demand Anchors", styles["table_hdr"]),
            Paragraph("Dist.", styles["table_hdr"]),
        ]
    ]
    for i in range(max_rows):
        c_poi = top_comps[i] if i < len(top_comps) else None
        a_poi = top_anchors[i] if i < len(top_anchors) else None
        poi_rows.append(
            [
                Paragraph(
                    sanitize_pdf_text(f"{c_poi.name} ({c_poi.osm_type})" if c_poi else "-"),
                    styles["table_cell"],
                ),
                Paragraph(
                    f"{int(round(c_poi.distance_m))}m" if c_poi else "-",
                    styles["table_cell"],
                ),
                Paragraph(
                    sanitize_pdf_text(f"{a_poi.name} ({a_poi.osm_type})" if a_poi else "-"),
                    styles["table_cell"],
                ),
                Paragraph(
                    f"{int(round(a_poi.distance_m))}m" if a_poi else "-",
                    styles["table_cell"],
                ),
            ]
        )

    poi_tbl = Table(
        poi_rows,
        colWidths=[content_width * 0.40, content_width * 0.10, content_width * 0.40, content_width * 0.10],
    )
    poi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE_800),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(poi_tbl)

    doc.build(story, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    return buf.getvalue()


def generate_project_pdf(
    title: str,
    sites: Sequence[SavedSiteDetail],
    project: Optional[ProjectSummary] = None,
    *,
    page_compression: int = 1,
) -> bytes:
    """Generate a multi-site executive shortlist comparison PDF on A4 pages."""
    sorted_sites = sorted(
        sites,
        key=lambda s: (-float(s.site_analysis.scoring.viability_score), s.label.lower()),
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=21 * mm,
        pageCompression=page_compression,
        title=f"Locentis Project Shortlist - {title}",
        author="Locentis Geospatial Intelligence",
    )

    styles = _build_styles()
    content_width = A4[0] - 32 * mm
    story: List[Any] = []

    utc_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    meta_parts = [f"Sites Included: {len(sorted_sites)}"]
    if project is not None:
        if project.city_slug:
            meta_parts.append(f"Target Hub: {project.city_slug.title()}")
        if project.default_category:
            meta_parts.append(
                f"Category: {CATEGORY_LABELS.get(project.default_category, project.default_category)}"
            )
        if project.target_monthly_rent_inr is not None:
            meta_parts.append(
                f"Monthly Rent Budget: {_format_inr(project.target_monthly_rent_inr)}/mo"
            )
    meta_parts.append(f"Generated: {utc_stamp}")

    banner_table = Table(
        [
            [
                Paragraph(
                    sanitize_pdf_text(f"LOCENTIS PROJECT SHORTLIST - {title}"),
                    styles["banner_title"],
                )
            ],
            [
                Paragraph(
                    sanitize_pdf_text(" | ".join(meta_parts)),
                    styles["banner_sub"],
                )
            ],
        ],
        colWidths=[content_width],
    )
    banner_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_900),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
            ]
        )
    )
    story.append(banner_table)
    story.append(Spacer(1, 8))

    # Executive Shortlist Ranking Table
    story.append(Paragraph("Executive Shortlist Ranking", styles["section"]))
    rank_rows = [
        [
            Paragraph("Rank", styles["table_hdr"]),
            Paragraph("Site Label", styles["table_hdr"]),
            Paragraph("City / Category", styles["table_hdr"]),
            Paragraph("LVI", styles["table_hdr"]),
            Paragraph("Rent / sq.ft", styles["table_hdr"]),
            Paragraph("Break-Even", styles["table_hdr"]),
            Paragraph("Payback", styles["table_hdr"]),
        ]
    ]

    for idx, site_item in enumerate(sorted_sites, start=1):
        sa = site_item.site_analysis
        sc = sa.scoring
        rent = sc.estimated_rent_inr_sqft
        rent_tag = "Quoted" if rent.source == "user_quoted" else "Est."
        rent_val = (
            float(rent.effective_rent_inr_sqft)
            if rent.effective_rent_inr_sqft is not None
            else float(rent.mid)
        )
        cat_label = CATEGORY_LABELS.get(site_item.business_category, site_item.business_category)
        payback_str = (
            f"{site_item.payback_months:.1f} mo"
            if site_item.payback_months is not None
            else "N/A"
        )
        rank_rows.append(
            [
                Paragraph(f"#{idx}", styles["table_cell_bold"]),
                Paragraph(sanitize_pdf_text(site_item.label), styles["table_cell_bold"]),
                Paragraph(
                    sanitize_pdf_text(f"{site_item.city_name} / {cat_label}"),
                    styles["table_cell"],
                ),
                Paragraph(
                    sanitize_pdf_text(f"{sc.viability_score:.1f} ({sc.grade})"),
                    styles["table_cell_bold"],
                ),
                Paragraph(
                    sanitize_pdf_text(f"Rs. {_format_num(rent_val)} [{rent_tag}]"),
                    styles["table_cell"],
                ),
                Paragraph(
                    f"{site_item.break_even_orders_day:.1f}/day",
                    styles["table_cell"],
                ),
                Paragraph(sanitize_pdf_text(payback_str), styles["table_cell"]),
            ]
        )

    rank_tbl = Table(
        rank_rows,
        colWidths=[
            content_width * 0.07,
            content_width * 0.25,
            content_width * 0.22,
            content_width * 0.13,
            content_width * 0.13,
            content_width * 0.10,
            content_width * 0.10,
        ],
    )
    rank_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE_800),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(rank_tbl)
    story.append(Spacer(1, 8))

    # Per-Site Executive Snapshots
    story.append(Paragraph("Per-Site Executive Snapshots", styles["section"]))
    for idx, site_item in enumerate(sorted_sites, start=1):
        sa = site_item.site_analysis
        sc = sa.scoring
        sub = sc.factor_breakdown.sub_scores
        pop = sc.population
        pop_txt = f"{pop.density_per_sqkm:,}/km2" if pop else "N/A"
        memo = _build_deterministic_memo(sa)
        top_strength = memo.strengths[0] if memo.strengths else "Balanced local fundamentals."
        top_risk = memo.risks[0] if memo.risks else "Validate lease & street frontage on site."

        lines: List[Any] = [
            Paragraph(
                sanitize_pdf_text(
                    f"#{idx}. {site_item.label} - LVI {sc.viability_score:.1f}/100 ({sc.grade}) | "
                    f"{site_item.city_name} ({sa.location.lat:.4f}, {sa.location.lng:.4f})"
                ),
                styles["table_cell_bold"],
            ),
            Paragraph(
                sanitize_pdf_text(
                    f"Sub-Scores -> Demand {sub.demand_pull:.1f}, Headroom {sub.competitive_headroom:.1f}, "
                    f"Synergy {sub.ecosystem_synergy:.1f}, Access {sub.accessibility:.1f} | "
                    f"WorldPop: {pop_txt} | Cluster: {sc.cluster_dynamics.cluster_state.replace('_', ' ').title()}"
                ),
                styles["body"],
            ),
            Paragraph(
                sanitize_pdf_text(f"+ Strength: {top_strength}"),
                styles["bullet"],
            ),
            Paragraph(
                sanitize_pdf_text(f"- Risk: {top_risk}"),
                styles["bullet"],
            ),
        ]
        if site_item.notes and site_item.notes.strip():
            lines.append(
                Paragraph(
                    sanitize_pdf_text(f"Notes: {site_item.notes.strip()}"),
                    styles["muted"],
                )
            )

        card = Table([[lines]], colWidths=[content_width])
        card.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                    ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(card)
        story.append(Spacer(1, 6))

    doc.build(story, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    return buf.getvalue()
