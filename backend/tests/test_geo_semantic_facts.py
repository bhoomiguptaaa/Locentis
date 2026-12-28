from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.models.schemas import (  # noqa: E402
    CatchmentInfo,
    LocationSummary,
    POIBuckets,
    POICounts,
    PopulationMetrics,
    SiteAnalyzeResponse,
)
from app.services.fact_compiler import compile_scan_facts  # noqa: E402
from app.services.geo_retriever import (  # noqa: E402
    build_fact_ledger,
    load_local_documents,
    reset_geo_docs_cache,
    retrieve_local_documents,
    retrieve_relevant_facts,
)
from app.services.scoring_service import score_site  # noqa: E402


def _make_poi(
    poi_id: str,
    name: str,
    bucket: str,
    osm_type: str,
    lat: float,
    lng: float,
    distance_m: float,
) -> Dict[str, Any]:
    return {
        "id": poi_id,
        "name": name,
        "bucket": bucket,
        "osm_type": osm_type,
        "lat": lat,
        "lng": lng,
        "distance_m": distance_m,
    }


def _build_site_analysis(
    *,
    lat: float = 26.8467,
    lng: float = 80.9462,
    city_name: str = "Lucknow",
    business_category: str = "cafe_fnb",
    service_mode: str = "walk_in",
    radius_m: int = 1000,
    travel_time_min: Optional[int] = None,
    user_rent_inr_sqft: Optional[float] = None,
) -> SiteAnalyzeResponse:
    competitors: List[Dict[str, Any]] = [
        _make_poi("node/c1", "Hazratganj Espresso", "competitors", "amenity:cafe", lat + 0.0008, lng + 0.0005, 110.0),
        _make_poi("node/c2", "Ganj Bakehouse", "competitors", "amenity:bakery", lat - 0.0012, lng + 0.0011, 180.0),
        _make_poi("node/c3", "Roast & Brew", "competitors", "amenity:cafe", lat + 0.0021, lng - 0.0014, 290.0),
        _make_poi("node/c4", "Royal Cafe", "competitors", "amenity:restaurant", lat + 0.0032, lng + 0.0020, 410.0),
        _make_poi("node/c5", "Awadh Bistro", "competitors", "amenity:restaurant", lat - 0.0038, lng - 0.0024, 520.0),
        _make_poi("node/c6", "Chai Junction", "competitors", "amenity:cafe", lat + 0.0050, lng + 0.0035, 670.0),
    ]
    anchors: List[Dict[str, Any]] = [
        _make_poi("node/a1", "Hazratganj Metro Station", "demand_anchors", "railway:station", lat + 0.0015, lng + 0.0018, 240.0),
        _make_poi("node/a2", "Janpath Market Complex", "demand_anchors", "shop:mall", lat + 0.0025, lng + 0.0022, 360.0),
        _make_poi("node/a3", "Commercial Plaza", "demand_anchors", "office:company", lat - 0.0028, lng + 0.0019, 430.0),
        _make_poi("node/a4", "National P.G. College", "demand_anchors", "amenity:college", lat + 0.0040, lng - 0.0032, 580.0),
        _make_poi("node/a5", "Civil Hospital", "demand_anchors", "amenity:hospital", lat - 0.0042, lng - 0.0030, 640.0),
        _make_poi("node/a6", "Lucknow Heights Apartments", "demand_anchors", "building:apartments", lat + 0.0055, lng + 0.0040, 760.0),
    ]
    complementary: List[Dict[str, Any]] = [
        _make_poi("node/s1", "Universal Booksellers", "complementary", "shop:books", lat + 0.0005, lng + 0.0006, 85.0),
        _make_poi("node/s2", "Central Bank Plaza", "complementary", "amenity:bank", lat + 0.0018, lng - 0.0012, 230.0),
        _make_poi("node/s3", "Sahu Cinema Arcade", "complementary", "amenity:cinema", lat - 0.0024, lng + 0.0025, 390.0),
        _make_poi("node/s4", "CrossFit Studio", "complementary", "leisure:fitness_centre", lat - 0.0040, lng - 0.0015, 490.0),
    ]

    pois = {
        "competitors": competitors,
        "demand_anchors": anchors,
        "complementary": complementary,
    }
    pop = PopulationMetrics(
        estimated_population=54200,
        density_per_sqkm=17260,
        density_tier="high",
        cells_sampled=3,
        dataset_year=2020,
        source="worldpop-pilot-grid",
    )
    scoring = score_site(
        lat=lat,
        lng=lng,
        radius_m=radius_m,
        business_category=business_category,
        pois=pois,
        city_name=city_name,
        service_mode=service_mode,
        effective_radius_m=radius_m,
        population=pop,
        area_sqkm=3.14 if service_mode == "walk_in" else 12.56,
        user_rent_inr_sqft=user_rent_inr_sqft,
    )
    return SiteAnalyzeResponse(
        location=LocationSummary(lat=lat, lng=lng, city_name=city_name),
        radius_m=radius_m,
        business_category=business_category,
        cache_hit=True,
        data_source="postgis-geofabrik",
        counts=POICounts(
            competitors=len(competitors),
            demand_anchors=len(anchors),
            complementary=len(complementary),
            total=len(competitors) + len(anchors) + len(complementary),
        ),
        pois=POIBuckets(**pois),
        catchment=CatchmentInfo(
            mode=service_mode,
            radius_m=radius_m,
            travel_time_min=travel_time_min if service_mode == "delivery" else None,
            provider="estimated-road-isochrone" if service_mode == "delivery" else "geodesic-radius",
            area_sqkm=12.56 if service_mode == "delivery" else 3.14,
            polygon=None,
        ),
        scoring=scoring,
    )


@pytest.fixture(autouse=True)
def reset_docs_cache():
    reset_geo_docs_cache()
    yield
    reset_geo_docs_cache()


def test_compile_scan_facts_complete_deterministic_and_anchored():
    site = _build_site_analysis()
    raw_dict = site.model_dump()
    raw_snapshot = copy.deepcopy(raw_dict)

    facts_a = compile_scan_facts(raw_dict)
    facts_b = compile_scan_facts(site)

    # Input dict must never be mutated and outputs must match deterministically
    assert raw_dict == raw_snapshot
    assert [(f.fact_id, f.statement, f.numeric_tokens) for f in facts_a] == [
        (f.fact_id, f.statement, f.numeric_tokens) for f in facts_b
    ]

    by_id = {f.fact_id: f for f in facts_a}

    required_ids = {
        "F-SCORE-LVI",
        "F-SCORE-DEMAND",
        "F-SCORE-COMP",
        "F-SCORE-SYNERGY",
        "F-SCORE-ACCESS",
        "F-COUNT-COMP",
        "F-COUNT-ANCHOR",
        "F-COUNT-SYNERGY",
        "F-COUNT-TOTAL",
        "F-RENT-EST",
        "F-RENT-EFF",
        "F-POP-TOTAL",
        "F-CATCHMENT",
        "F-QUAD-BEST",
        "F-QUAD-NW",
        "F-QUAD-NE",
        "F-QUAD-SW",
        "F-QUAD-SE",
        "F-CLUSTER-STATE",
        "F-RISK-1",
    }
    assert required_ids.issubset(by_id.keys())
    for i in range(1, 6):
        assert f"F-DIST-COMP-{i}" in by_id
        assert f"F-DIST-ANCHOR-{i}" in by_id
    for i in range(1, 4):
        assert f"F-DIST-SYNERGY-{i}" in by_id

    # Verify individual POI anchor accuracy
    nearest_anchor = by_id["F-DIST-ANCHOR-1"]
    assert nearest_anchor.source_ref == "osm:node/a1"
    assert nearest_anchor.evidence.target_type == "poi"
    assert nearest_anchor.evidence.poi_ids == ["node/a1"]
    assert nearest_anchor.evidence.lat == site.pois.demand_anchors[0].lat
    assert nearest_anchor.evidence.lng == site.pois.demand_anchors[0].lng
    assert 240.0 in nearest_anchor.numeric_tokens

    # Model-estimate mode must not emit F-RENT-QUOTED
    assert "F-RENT-QUOTED" not in by_id
    assert by_id["F-RENT-EFF"].source_type == "scoring_engine"

    # Quoted rent override emits F-RENT-QUOTED + user_input F-RENT-EFF
    quoted_site = _build_site_analysis(user_rent_inr_sqft=78.0)
    quoted_facts = {f.fact_id: f for f in compile_scan_facts(quoted_site)}
    assert "F-RENT-QUOTED" in quoted_facts
    assert quoted_facts["F-RENT-QUOTED"].source_type == "user_input"
    assert 78.0 in quoted_facts["F-RENT-QUOTED"].numeric_tokens
    assert quoted_facts["F-RENT-EFF"].source_type == "user_input"
    assert 78.0 in quoted_facts["F-RENT-EFF"].numeric_tokens


def test_local_policy_corpus_and_strict_city_isolation():
    docs = load_local_documents()
    assert len(docs) == 18
    assert sum(1 for d in docs if d.city_slug == "lucknow") == 6
    assert sum(1 for d in docs if d.city_slug == "jaipur") == 6
    assert sum(1 for d in docs if d.city_slug == "india") == 6

    # Lucknow Hazratganj café scan must surface Hazratganj zoning doc and ZERO Jaipur docs
    lko_docs = retrieve_local_documents(
        lat=26.8467,
        lng=80.9462,
        city_name="Lucknow",
        business_category="cafe_fnb",
        service_mode="walk_in",
        query="facade signage parking setback",
        top_k=4,
    )
    lko_ids = [d.doc_id for d in lko_docs]
    assert "DOC-LKO-ZONING-01" in lko_ids
    assert all(not did.startswith("DOC-JPR-") for did in lko_ids)

    # Jaipur C-Scheme / Pink City scan must retrieve Jaipur docs and ZERO Lucknow docs
    jpr_docs = retrieve_local_documents(
        lat=26.9180,
        lng=75.8150,
        city_name="Jaipur",
        business_category="cafe_fnb",
        service_mode="walk_in",
        query="heritage facade signage",
        top_k=4,
    )
    jpr_ids = [d.doc_id for d in jpr_docs]
    assert any(did.startswith("DOC-JPR-") for did in jpr_ids)
    assert all(not did.startswith("DOC-LKO-") for did in jpr_ids)

    # Cloud kitchen delivery scan must retrieve FSSAI + delivery zoning docs
    ck_docs = retrieve_local_documents(
        lat=26.8467,
        lng=80.9462,
        city_name="Lucknow",
        business_category="cloud_kitchen",
        service_mode="delivery",
        query="",
        top_k=4,
    )
    ck_ids = [d.doc_id for d in ck_docs]
    assert "DOC-IND-FSSAI-01" in ck_ids
    assert any(d.topic == "delivery_ops" for d in ck_docs)


def test_retrieve_relevant_facts_memo_and_chat_intents():
    site = _build_site_analysis(user_rent_inr_sqft=90.0)
    ledger = build_fact_ledger(site, top_docs=4)
    assert len(ledger.retrieved_documents) == 4
    assert any(f.fact_id == "DOC-LKO-ZONING-01" for f in ledger.facts)

    # Memo bundle captures core verdict, rent, quadrant, cluster, population, docs
    memo_facts = retrieve_relevant_facts(ledger, intent="memo", max_facts=24)
    memo_ids = [f.fact_id for f in memo_facts]
    assert "F-SCORE-LVI" in memo_ids
    assert "F-RENT-QUOTED" in memo_ids
    assert "F-QUAD-BEST" in memo_ids
    assert "F-CLUSTER-STATE" in memo_ids
    assert "F-POP-TOTAL" in memo_ids
    assert any(fid.startswith("DOC-") for fid in memo_ids)

    # Chat intent routing
    rent_facts = retrieve_relevant_facts(
        ledger,
        query="Is my ₹90/sq.ft rent quote justified vs local benchmarks?",
        intent="chat",
        max_facts=8,
    )
    assert rent_facts[0].fact_id == "F-SCORE-LVI"
    assert any(f.fact_id in ("F-RENT-QUOTED", "F-RENT-EST", "F-RENT-EFF") for f in rent_facts[:4])

    comp_facts = retrieve_relevant_facts(
        ledger,
        query="Which direct competitors sit nearest to this site?",
        intent="chat",
        max_facts=8,
    )
    assert any(f.fact_id == "F-COUNT-COMP" or f.fact_id.startswith("F-DIST-COMP-") for f in comp_facts[:5])

    zoning_ledger = build_fact_ledger(
        site,
        query="Hazratganj heritage signage facade parking rules",
        top_docs=4,
    )
    zoning_facts = retrieve_relevant_facts(
        zoning_ledger,
        query="What Hazratganj heritage signage or parking zoning rules apply?",
        intent="chat",
        max_facts=8,
    )
    assert any(f.category == "zoning_doc" for f in zoning_facts[:5])


def test_geo_semantic_endpoints():
    site = _build_site_analysis()

    with TestClient(app) as client:
        all_docs_resp = client.get("/api/v1/geo/documents")
        assert all_docs_resp.status_code == 200
        assert len(all_docs_resp.json()) == 18

        lko_docs_resp = client.get("/api/v1/geo/documents?city_slug=lucknow")
        assert lko_docs_resp.status_code == 200
        lko_list = lko_docs_resp.json()
        assert len(lko_list) == 6
        assert all(d["city_slug"] == "lucknow" for d in lko_list)

        health_india_resp = client.get(
            "/api/v1/geo/documents?city_slug=india&business_category=health_wellness"
        )
        assert health_india_resp.status_code == 200
        health_ids = {d["doc_id"] for d in health_india_resp.json()}
        assert health_ids == {"DOC-IND-HEALTH-01", "DOC-IND-SHOPACT-01"}

        facts_resp = client.post(
            "/api/v1/geo/facts",
            json={
                "site_analysis": site.model_dump(mode="json"),
                "query": "Hazratganj signage and competitor threat",
                "intent": "chat",
                "max_facts": 16,
            },
        )
        assert facts_resp.status_code == 200
        body = facts_resp.json()
        assert len(body["selected_facts"]) <= 16
        assert body["selected_fact_ids"] == [f["fact_id"] for f in body["selected_facts"]]
        assert body["selected_fact_ids"][0] == "F-SCORE-LVI"
        doc_ids = [d["doc_id"] for d in body["ledger"]["retrieved_documents"]]
        assert "DOC-LKO-ZONING-01" in doc_ids
        assert all(not did.startswith("DOC-JPR-") for did in doc_ids)
