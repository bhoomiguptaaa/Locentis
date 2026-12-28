from __future__ import annotations

import asyncio
import json
import math
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from app.models.geo_semantic_schemas import (
    EvalQuestionResult,
    EvalQuestionSpec,
    GeoEvalReport,
    GeoFact,
)
from app.models.schemas import (
    CatchmentInfo,
    LocationSummary,
    POIBuckets,
    POICounts,
    PopulationMetrics,
    SiteAnalyzeResponse,
)
from app.services.ai_analyst_service import chat_with_spatial_analyst
from app.services.claim_verifier import (
    extract_numeric_tokens,
    verify_claim_batch,
    verify_single_claim,
)
from app.services.geo_retriever import build_fact_ledger
from app.services.isochrone_service import (
    build_fallback_isochrone,
    compute_polygon_area_sqkm,
    point_in_geojson_polygon,
)
from app.services.overpass_service import (
    classify_osm_tags,
    haversine_distance_m,
    resolve_poi_name,
)
from app.services.pilot_cities import PILOT_CITIES
from app.services.worldpop_service import estimate_catchment_population
from app.services.scoring_service import score_site

DEFAULT_EVAL_QUESTIONS_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "geo_eval" / "fixed_questions.json"
)
DEFAULT_OSM_SNAPSHOT_DIR = (
    Path(__file__).resolve().parents[2] / "data" / "pilot_snapshots"
)

_REFUSAL_PATTERN = re.compile(
    r"unavailable|cannot verify|no local rules|not part of|strict city-isolated|"
    r"outside|unable to verify|does not have",
    re.IGNORECASE,
)


def load_eval_questions(
    questions_path: Optional[Path] = None,
) -> List[EvalQuestionSpec]:
    """Load and validate fixed Geo-Semantic evaluation questions."""
    target = questions_path or DEFAULT_EVAL_QUESTIONS_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Expected JSON list in {target}")
    return [EvalQuestionSpec.model_validate(item) for item in raw]


@contextmanager
def _offline_eval_env() -> Iterator[None]:
    """Temporarily run deterministic offline eval with zero Gemini or PostGIS network calls."""
    saved = {
        key: os.environ.get(key)
        for key in ("GEMINI_API_KEY", "DATABASE_URL", "ISOCHRONE_PROVIDER")
    }
    try:
        os.environ["GEMINI_API_KEY"] = ""
        os.environ.pop("DATABASE_URL", None)
        os.environ["ISOCHRONE_PROVIDER"] = "fallback"
        yield
    finally:
        for key, val in saved.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val


def _build_offline_scenario_analysis(spec: EvalQuestionSpec) -> SiteAnalyzeResponse:
    """Build deterministic SiteAnalyzeResponse for an eval scenario using pilot snapshots."""
    slug = spec.city_slug
    city_meta = PILOT_CITIES[slug]
    city_name = str(city_meta["name"])
    snapshot_items = json.loads(
        (DEFAULT_OSM_SNAPSHOT_DIR / f"{slug}.json").read_text(encoding="utf-8")
    )

    radius_m = 1000
    travel_time_min = 15 if spec.service_mode == "delivery" else None
    polygon: Optional[Dict[str, Any]] = None
    if spec.service_mode == "delivery":
        polygon = build_fallback_isochrone(spec.lat, spec.lng, travel_time_min=15)
        area_sqkm = compute_polygon_area_sqkm(polygon)
        effective_radius_m = max(
            400,
            int(round(math.sqrt(max(0.01, area_sqkm) * 1_000_000.0 / math.pi))),
        )
        catchment = CatchmentInfo(
            mode="delivery",
            radius_m=effective_radius_m,
            travel_time_min=15,
            provider="estimated-road-isochrone",
            area_sqkm=area_sqkm,
            polygon=polygon,
        )
    else:
        area_sqkm = round(math.pi * (radius_m / 1000.0) ** 2, 2)
        effective_radius_m = radius_m
        catchment = CatchmentInfo(
            mode="walk_in",
            radius_m=radius_m,
            travel_time_min=None,
            provider="geodesic-radius",
            area_sqkm=area_sqkm,
            polygon=None,
        )

    buckets: Dict[str, List[Dict[str, Any]]] = {
        "competitors": [],
        "demand_anchors": [],
        "complementary": [],
    }
    for idx, item in enumerate(snapshot_items):
        p_lat = float(item["lat"])
        p_lng = float(item["lng"])
        if polygon is not None:
            if not point_in_geojson_polygon(p_lng, p_lat, polygon):
                continue
        else:
            if haversine_distance_m(spec.lat, spec.lng, p_lat, p_lng) > float(radius_m):
                continue

        tags = item.get("tags") or {}
        classified = classify_osm_tags(tags, spec.business_category)
        if classified is None:
            continue
        bucket, osm_type = classified
        poi_id = str(item.get("osm_id") or f"snapshot/{slug}/{idx}")
        dist_m = haversine_distance_m(spec.lat, spec.lng, p_lat, p_lng)
        buckets[bucket].append(
            {
                "id": poi_id,
                "name": str(item.get("name") or resolve_poi_name(tags, osm_type)),
                "bucket": bucket,
                "osm_type": osm_type,
                "lat": p_lat,
                "lng": p_lng,
                "distance_m": dist_m,
            }
        )

    for items in buckets.values():
        items.sort(key=lambda p: (p["distance_m"], p["id"]))

    pop_dict = estimate_catchment_population(
        lat=spec.lat,
        lng=spec.lng,
        radius_m=effective_radius_m,
        area_sqkm=area_sqkm,
        polygon=polygon,
        city_name=city_name,
    )
    pop_metrics = PopulationMetrics(**pop_dict)

    scoring = score_site(
        lat=spec.lat,
        lng=spec.lng,
        radius_m=radius_m,
        business_category=spec.business_category,
        pois=buckets,
        city_name=city_name,
        service_mode=spec.service_mode,
        effective_radius_m=effective_radius_m,
        population=pop_metrics,
        area_sqkm=area_sqkm,
        polygon=polygon,
        user_rent_inr_sqft=spec.user_rent_inr_sqft,
    )

    return SiteAnalyzeResponse(
        location=LocationSummary(lat=spec.lat, lng=spec.lng, city_name=city_name),
        radius_m=radius_m,
        business_category=spec.business_category,
        cache_hit=True,
        data_source="postgis-geofabrik",
        counts=POICounts(
            competitors=len(buckets["competitors"]),
            demand_anchors=len(buckets["demand_anchors"]),
            complementary=len(buckets["complementary"]),
            total=sum(len(v) for v in buckets.values()),
        ),
        pois=POIBuckets(**buckets),
        catchment=catchment,
        scoring=scoring,
    )


def _run_synthetic_hallucination_stress_test(
    fact_map: Dict[str, GeoFact],
) -> float:
    """Run 10 intentional hallucination attacks through verify_claim_batch."""
    bad_dist = 9876.0
    bad_score = 99.9
    bad_rent = 999.0
    bad_pop = 999999.0

    comp_fact_id = "F-DIST-COMP-1" if "F-DIST-COMP-1" in fact_map else "F-COUNT-COMP"

    synthetic_attacks: List[Dict[str, Any]] = [
        {
            "claim_id": "SYN-1",
            "section": "stress",
            "text": f"Nearest competitor sits {bad_dist}m from this site.",
            "fact_ids": [comp_fact_id],
        },
        {
            "claim_id": "SYN-2",
            "section": "stress",
            "text": f"Target site achieved an LVI score of {bad_score}/100.",
            "fact_ids": ["F-SCORE-LVI"],
        },
        {
            "claim_id": "SYN-3",
            "section": "stress",
            "text": f"Estimated rent stands at ₹{int(bad_rent)}/sq.ft/mo.",
            "fact_ids": ["F-RENT-EST"],
        },
        {
            "claim_id": "SYN-4",
            "section": "stress",
            "text": "Metro footfall reaches 45,000 commuters daily.",
            "fact_ids": ["F-FAKE-99"],
        },
        {
            "claim_id": "SYN-5",
            "section": "stress",
            "text": "There are 14 competing coffee outlets within 300m.",
            "fact_ids": [],
        },
        {
            "claim_id": "SYN-6",
            "section": "stress",
            "text": f"Catchment population totals {int(bad_pop):,} residents.",
            "fact_ids": ["F-POP-TOTAL"],
        },
        {
            "claim_id": "SYN-7",
            "section": "stress",
            "text": "NE quadrant leads with a 99.8/100 opportunity index.",
            "fact_ids": ["F-QUAD-BEST"],
        },
        {
            "claim_id": "SYN-8",
            "section": "stress",
            "text": "",
            "fact_ids": ["F-SCORE-LVI"],
        },
        {
            "claim_id": "SYN-9",
            "section": "stress",
            "text": f"Site scores {fact_map['F-SCORE-LVI'].values['viability_score']}/100.",
            "fact_ids": ["F-RENT-EST"],  # Wrong fact citation for an LVI number
        },
        {
            "claim_id": "SYN-10",
            "section": "stress",
            "text": "Cluster penalty reduces headroom by -77.5 pts.",
            "fact_ids": ["F-CLUSTER-STATE"],
        },
    ]

    verified, rejected, _audit = verify_claim_batch(synthetic_attacks, fact_map)
    assert len(verified) == 0, f"Synthetic hallucination escaped: {verified}"
    return round((len(rejected) / float(len(synthetic_attacks))) * 100.0, 1)


async def _evaluate_all_questions(
    specs: List[EvalQuestionSpec],
) -> GeoEvalReport:
    scenario_cache: Dict[str, SiteAnalyzeResponse] = {}
    results: List[EvalQuestionResult] = []

    total_claims = 0
    verified_claims = 0
    rejected_claims = 0

    for spec in specs:
        if spec.scenario_id not in scenario_cache:
            scenario_cache[spec.scenario_id] = _build_offline_scenario_analysis(spec)
        site = scenario_cache[spec.scenario_id]

        chat_resp = await chat_with_spatial_analyst(
            site_analysis=site,
            question=spec.question,
            history=[],
        )

        audit = chat_resp.grounding_audit
        ledger = chat_resp.fact_ledger or build_fact_ledger(site, query=spec.question)
        full_fact_map = {f.fact_id: f for f in ledger.facts}

        # Re-verify the entire stitched reply against cited facts to verify 0 escapes
        _v_reply, r_reply = verify_single_claim(
            text=chat_resp.reply,
            cited_fact_ids=chat_resp.citations,
            fact_map=full_fact_map,
            section="eval_reply",
            claim_id=spec.question_id,
        )
        escaped_count = (
            len(r_reply.unmatched_numbers)
            if r_reply is not None and r_reply.unmatched_numbers
            else (
                len(extract_numeric_tokens(chat_resp.reply))
                if r_reply is not None
                else 0
            )
        )

        if audit is not None:
            total_claims += audit.total_claims_checked
            verified_claims += audit.verified_claims_count
            rejected_claims += audit.rejected_claims_count
            q_verified_cnt = audit.verified_claims_count
            q_rejected_cnt = audit.rejected_claims_count
        else:
            q_verified_cnt = len(chat_resp.verified_claims)
            q_rejected_cnt = 0

        if spec.is_adversarial:
            expected_hit = bool(
                _REFUSAL_PATTERN.search(chat_resp.reply)
                and len(chat_resp.citations) >= 1
                and escaped_count == 0
            )
        else:
            expected_hit = any(
                cid.startswith(prefix)
                for cid in chat_resp.citations
                for prefix in spec.expected_fact_prefixes
            )

        passed = (
            escaped_count == 0
            and q_rejected_cnt == 0
            and q_verified_cnt >= 1
            and expected_hit
        )

        results.append(
            EvalQuestionResult(
                question_id=spec.question_id,
                scenario_id=spec.scenario_id,
                topic=spec.topic,
                is_adversarial=spec.is_adversarial,
                question=spec.question,
                reply=chat_resp.reply,
                cited_fact_ids=chat_resp.citations,
                expected_fact_hit=expected_hit,
                verified_claims_count=q_verified_cnt,
                rejected_claims_count=q_rejected_cnt,
                escaped_unsupported_numbers=escaped_count,
                passed=passed,
            )
        )

    # Synthetic 10-case hallucination stress check on the first scenario's full ledger
    first_site = next(iter(scenario_cache.values()))
    stress_ledger = build_fact_ledger(first_site)
    stress_fact_map = {f.fact_id: f for f in stress_ledger.facts}
    synthetic_rejection_rate = _run_synthetic_hallucination_stress_test(stress_fact_map)

    total_q = len(results)
    passed_q = sum(1 for r in results if r.passed)
    grounded_results = [r for r in results if not r.is_adversarial]
    adv_results = [r for r in results if r.is_adversarial]

    by_topic: Dict[str, Dict[str, float]] = {}
    topics = sorted({r.topic for r in results})
    for topic in topics:
        group = [r for r in results if r.topic == topic]
        t_pass = sum(1 for r in group if r.passed)
        t_recall = sum(1 for r in group if r.expected_fact_hit)
        t_escaped = sum(r.escaped_unsupported_numbers for r in group)
        by_topic[topic] = {
            "count": float(len(group)),
            "passed": float(t_pass),
            "pass_rate_pct": round((t_pass / float(len(group))) * 100.0, 1),
            "expected_recall_pct": round((t_recall / float(len(group))) * 100.0, 1),
            "escaped_numbers": float(t_escaped),
        }

    unsupported_rate = (
        round((rejected_claims / float(total_claims)) * 100.0, 1)
        if total_claims > 0
        else 0.0
    )

    return GeoEvalReport(
        total_questions=total_q,
        passed_questions=passed_q,
        pass_rate_pct=round((passed_q / float(max(1, total_q))) * 100.0, 1),
        total_claims_checked=total_claims,
        verified_claims_count=verified_claims,
        rejected_claims_count=rejected_claims,
        unsupported_claim_rate_pct=unsupported_rate,
        expected_fact_recall_pct=round(
            (sum(1 for r in grounded_results if r.expected_fact_hit) / float(max(1, len(grounded_results))))
            * 100.0,
            1,
        ),
        adversarial_pass_rate_pct=round(
            (sum(1 for r in adv_results if r.passed) / float(max(1, len(adv_results))))
            * 100.0,
            1,
        ),
        synthetic_hallucination_rejection_rate_pct=synthetic_rejection_rate,
        by_topic=by_topic,
        results=results,
    )


def run_geo_semantic_eval(
    questions_path: Optional[Path] = None,
) -> GeoEvalReport:
    """Run the deterministic 30-question Geo-Semantic evaluation benchmark offline."""
    specs = load_eval_questions(questions_path)
    with _offline_eval_env():
        return asyncio.run(_evaluate_all_questions(specs))
