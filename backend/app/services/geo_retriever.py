from __future__ import annotations

import json
import math
import re
import threading
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

from app.models.geo_semantic_schemas import (
    EvidenceAnchor,
    FactLedger,
    GeoFact,
    LocalPolicyDocument,
)
from app.models.schemas import SiteAnalyzeResponse
from app.services.claim_verifier import extract_numeric_tokens
from app.services.fact_compiler import compile_scan_facts
from app.services.overpass_service import haversine_distance_m
from app.services.pilot_cities import get_pilot_city_for_coords

DEFAULT_GEO_DOCS_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "geo_docs" / "local_zoning_docs.json"
)

_DOCS_LOCK = threading.Lock()
_DOCS_CACHE: Optional[List[LocalPolicyDocument]] = None

_TOKEN_RE = re.compile(r"[a-z0-9]+")

CITY_SLUG_ALIASES: Dict[str, str] = {
    "lucknow": "lucknow",
    "lko": "lucknow",
    "jaipur": "jaipur",
    "jpr": "jaipur",
    "bengaluru": "bengaluru",
    "bangalore": "bengaluru",
    "mumbai": "mumbai",
    "new delhi": "new delhi",
    "delhi": "new delhi",
    "hyderabad": "hyderabad",
    "pune": "pune",
}


def reset_geo_docs_cache() -> None:
    """Clear the cached local zoning & regulatory document list (for tests)."""
    global _DOCS_CACHE
    with _DOCS_LOCK:
        _DOCS_CACHE = None


def load_local_documents(
    docs_path: Optional[Path] = None,
) -> List[LocalPolicyDocument]:
    """Load and validate the curated local zoning & commercial policy documents."""
    global _DOCS_CACHE
    if docs_path is None:
        with _DOCS_LOCK:
            if _DOCS_CACHE is not None:
                return list(_DOCS_CACHE)

    target_path = docs_path or DEFAULT_GEO_DOCS_PATH
    raw_items = json.loads(target_path.read_text(encoding="utf-8"))
    if not isinstance(raw_items, list):
        raise ValueError(f"Expected JSON list in geo docs corpus: {target_path}")

    docs = [LocalPolicyDocument.model_validate(item) for item in raw_items]
    if docs_path is None:
        with _DOCS_LOCK:
            _DOCS_CACHE = docs
    return list(docs)


def _tokenize(text: str) -> List[str]:
    return _TOKEN_RE.findall(text.lower())


def _extract_numeric_tokens(text: str) -> List[float]:
    return extract_numeric_tokens(text)


def compute_bm25_scores(
    query: str,
    corpus_tokens: List[List[str]],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> List[float]:
    """Pure-Python BM25 lexical similarity scores across tokenized documents."""
    n_docs = len(corpus_tokens)
    if n_docs == 0:
        return []
    query_terms = _tokenize(query)
    if not query_terms:
        return [0.0] * n_docs

    avg_dl = sum(len(doc) for doc in corpus_tokens) / float(n_docs)
    if avg_dl <= 0.0:
        return [0.0] * n_docs

    doc_freqs: Counter = Counter()
    tf_maps: List[Counter] = []
    for doc_toks in corpus_tokens:
        tf = Counter(doc_toks)
        tf_maps.append(tf)
        for term in tf.keys():
            doc_freqs[term] += 1

    scores: List[float] = []
    for idx, doc_toks in enumerate(corpus_tokens):
        dl = float(len(doc_toks))
        if dl <= 0.0:
            scores.append(0.0)
            continue
        tf = tf_maps[idx]
        total = 0.0
        for term in query_terms:
            freq = tf.get(term, 0)
            if freq <= 0:
                continue
            df = doc_freqs.get(term, 0)
            idf = math.log(((n_docs - df + 0.5) / (df + 0.5)) + 1.0)
            denom = freq + k1 * (1.0 - b + b * (dl / avg_dl))
            total += idf * ((freq * (k1 + 1.0)) / denom)
        scores.append(round(total, 4))
    return scores


def detect_city_slug(
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    city_name: Optional[str] = None,
) -> str:
    """Resolve canonical city slug prioritizing pilot coordinate bounding boxes."""
    if lat is not None and lng is not None:
        pilot = get_pilot_city_for_coords(float(lat), float(lng))
        if pilot is not None:
            return str(pilot["slug"]).lower()

    if city_name:
        normalized = " ".join(city_name.strip().lower().split())
        if normalized in CITY_SLUG_ALIASES:
            return CITY_SLUG_ALIASES[normalized]
        for key, slug in CITY_SLUG_ALIASES.items():
            if key in normalized:
                return slug
        return normalized
    return ""


def _doc_search_text(doc: LocalPolicyDocument) -> str:
    return " ".join(
        [
            doc.doc_id,
            doc.city_slug,
            doc.locality or "",
            doc.topic.replace("_", " "),
            doc.title,
            doc.summary,
            " ".join(doc.key_rules),
            doc.authority,
        ]
    )


def retrieve_local_documents(
    *,
    lat: float,
    lng: float,
    city_name: Optional[str],
    business_category: str,
    service_mode: str = "walk_in",
    query: str = "",
    top_k: int = 4,
    docs_path: Optional[Path] = None,
) -> List[LocalPolicyDocument]:
    """Retrieve city-isolated regulatory & zoning docs ranked by location, category, and BM25."""
    all_docs = load_local_documents(docs_path)
    target_city_slug = detect_city_slug(lat=lat, lng=lng, city_name=city_name)

    # Strict city isolation: only exact city docs or India-wide docs are eligible.
    city_eligible: List[LocalPolicyDocument] = [
        doc
        for doc in all_docs
        if doc.city_slug == "india"
        or (target_city_slug and doc.city_slug == target_city_slug)
    ]

    # Filter out docs restricted exclusively to unrelated categories unless matching wildcard.
    candidates: List[LocalPolicyDocument] = [
        doc
        for doc in city_eligible
        if "all" in doc.business_categories
        or business_category in doc.business_categories
    ]
    if not candidates:
        candidates = city_eligible

    corpus_tokens = [_tokenize(_doc_search_text(doc)) for doc in candidates]
    bm25_scores = compute_bm25_scores(query, corpus_tokens)

    scored: List[Tuple[float, int, LocalPolicyDocument]] = []
    for idx, doc in enumerate(candidates):
        score = bm25_scores[idx] * 2.0

        # Spatial locality boost when document defines a localized corridor radius
        if doc.lat is not None and doc.lng is not None and doc.radius_m is not None:
            dist_m = haversine_distance_m(float(lat), float(lng), float(doc.lat), float(doc.lng))
            if dist_m <= float(doc.radius_m):
                proximity = 1.0 - (dist_m / max(1.0, float(doc.radius_m)))
                score += 6.0 + 4.0 * proximity
            elif target_city_slug and doc.city_slug == target_city_slug:
                # Far corridor within same city: low baseline so city-wide/India docs still surface
                score += 0.35
        elif target_city_slug and doc.city_slug == target_city_slug:
            # City-wide policy digest for the scanned city
            score += 2.2

        # Exact business category match vs wildcard
        if business_category in doc.business_categories:
            score += 3.0
        elif "all" in doc.business_categories:
            score += 1.2

        # Mode & essential regulatory alignment
        if service_mode == "delivery" and doc.topic == "delivery_ops":
            score += 2.5
        if doc.topic == "licensing" and business_category in doc.business_categories:
            score += 1.6
        if doc.topic == "rent_norms" and re.search(
            r"rent|lease|deposit|escalation|cam|cost", query.lower()
        ):
            score += 3.0
        if doc.topic == "heritage_restriction" and re.search(
            r"heritage|facade|signage|walled|setback", query.lower()
        ):
            score += 3.0
        if doc.topic == "licensing" and re.search(
            r"licen|fssai|fire|noc|lpg|clinic|biomedical|shop|trade|permit|exhaust|vent",
            query.lower(),
        ):
            score += 3.0
        if doc.topic == "delivery_ops" and re.search(
            r"dark.?store|rider|staging|delivery|cloud|dispatch|cold.?chain|noise",
            query.lower(),
        ):
            score += 3.0

        scored.append((round(score, 6), idx, doc))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[: max(1, top_k)]]


def document_to_geo_fact(doc: LocalPolicyDocument) -> GeoFact:
    """Convert a retrieved LocalPolicyDocument into an EvidenceAnchor-backed GeoFact."""
    rules_preview = " ".join(doc.key_rules[:2]).strip()
    locality_label = doc.locality or doc.city_slug.title()
    statement = f"{doc.title} ({locality_label}): {doc.summary}"
    if rules_preview:
        statement += f" Key rules: {rules_preview}"

    return GeoFact(
        fact_id=doc.doc_id,
        category="zoning_doc",
        statement=statement,
        values={
            "doc_id": doc.doc_id,
            "city_slug": doc.city_slug,
            "locality": doc.locality,
            "topic": doc.topic,
            "title": doc.title,
            "authority": doc.authority,
            "provenance": doc.provenance,
            "key_rules": doc.key_rules,
        },
        numeric_tokens=_extract_numeric_tokens(statement),
        source_type="local_document",
        source_ref=doc.authority,
        evidence=EvidenceAnchor(
            target_type="document",
            lat=doc.lat,
            lng=doc.lng,
            label=doc.title,
        ),
    )


def build_fact_ledger(
    site_analysis: Union[SiteAnalyzeResponse, Dict[str, Any]],
    *,
    query: str = "",
    top_docs: int = 4,
    docs_path: Optional[Path] = None,
) -> FactLedger:
    """Compile scan facts and merge retrieved city-scoped local policy documents."""
    site = (
        site_analysis
        if isinstance(site_analysis, SiteAnalyzeResponse)
        else SiteAnalyzeResponse.model_validate(site_analysis)
    )
    service_mode = site.catchment.mode if site.catchment is not None else "walk_in"
    city_label = (site.location.city_name or "India Pin").strip()

    scan_facts = compile_scan_facts(site)
    retrieved_docs = retrieve_local_documents(
        lat=float(site.location.lat),
        lng=float(site.location.lng),
        city_name=site.location.city_name,
        business_category=site.business_category,
        service_mode=service_mode,
        query=query,
        top_k=top_docs,
        docs_path=docs_path,
    )
    doc_facts = [document_to_geo_fact(doc) for doc in retrieved_docs]

    site_key = (
        f"{site.location.lat:.5f}:{site.location.lng:.5f}:"
        f"{site.radius_m}:{site.business_category}:{service_mode}"
    )
    return FactLedger(
        site_key=site_key,
        city_name=city_label,
        business_category=site.business_category,
        service_mode=service_mode,
        facts=scan_facts + doc_facts,
        retrieved_documents=retrieved_docs,
    )


def _select_memo_facts(facts: List[GeoFact], max_facts: int) -> List[GeoFact]:
    by_id = {f.fact_id: f for f in facts}
    ordered_ids: List[str] = []

    priority_prefixes = [
        "F-SCORE-LVI",
        "F-SCORE-DEMAND",
        "F-SCORE-COMP",
        "F-SCORE-SYNERGY",
        "F-SCORE-ACCESS",
        "F-RENT-QUOTED",
        "F-RENT-EFF",
        "F-RENT-EST",
        "F-POP-TOTAL",
        "F-CATCHMENT",
        "F-QUAD-BEST",
        "F-CLUSTER-STATE",
        "F-COUNT-COMP",
        "F-COUNT-ANCHOR",
        "F-COUNT-SYNERGY",
    ]
    for fid in priority_prefixes:
        if fid in by_id and fid not in ordered_ids:
            ordered_ids.append(fid)

    for f in facts:
        if f.category == "risk" and f.fact_id not in ordered_ids:
            ordered_ids.append(f.fact_id)

    for f in facts:
        if f.category == "zoning_doc" and f.fact_id not in ordered_ids:
            ordered_ids.append(f.fact_id)

    for fid in (
        "F-DIST-ANCHOR-1",
        "F-DIST-COMP-1",
        "F-DIST-SYNERGY-1",
        "F-DIST-ANCHOR-2",
        "F-DIST-COMP-2",
        "F-DIST-SYNERGY-2",
        "F-DIST-ANCHOR-3",
        "F-DIST-COMP-3",
        "F-COUNT-TOTAL",
    ):
        if fid in by_id and fid not in ordered_ids:
            ordered_ids.append(fid)

    for f in facts:
        if f.fact_id not in ordered_ids:
            ordered_ids.append(f.fact_id)

    selected = [by_id[fid] for fid in ordered_ids if fid in by_id]
    return selected[:max_facts]


def _intent_boost_for_fact(fact: GeoFact, query_lower: str) -> float:
    boost = 0.0
    fid = fact.fact_id
    topic = str(fact.values.get("topic", ""))

    if re.search(
        r"score|lvi|sub.?score|weight|breakdown|factor|demand pull|headroom|accessibility|synergy",
        query_lower,
    ):
        if fact.category == "score":
            boost += 7.0

    if re.search(r"rent|lease|sqft|sq\.ft|cost|deposit|escalation|price|margin|quote", query_lower):
        if fact.category == "rent":
            boost += 8.0
        elif topic == "rent_norms":
            boost += 6.5

    if re.search(r"compet|rival|threat|cannibal|saturation|cluster|agglomeration|peer", query_lower):
        if fid == "F-COUNT-COMP" or fid == "F-CLUSTER-STATE":
            boost += 7.5
        elif fid.startswith("F-DIST-COMP-"):
            boost += 7.0
        elif fid == "F-SCORE-COMP":
            boost += 7.2
        elif fact.category == "risk" and fact.values.get("flag") in (
            "HYPER_LOCAL_CANNIBALIZATION",
            "SATURATED_CATCHMENT",
        ):
            boost += 6.0

    if re.search(r"anchor|footfall|crowd|mall|metro|station|college|university|office|hospital", query_lower):
        if fid == "F-COUNT-ANCHOR" or fid == "F-SCORE-DEMAND":
            boost += 7.2
        elif fid.startswith("F-DIST-ANCHOR-"):
            boost += 7.0

    if re.search(
        r"zoning|permit|licen|parking|valet|heritage|fssai|fire|noc|lpg|byelaw|facade|signage|rule|compliance|setback|deposit|escalation|exhaust|biomedical|occupancy|rider|dark.?store",
        query_lower,
    ):
        if fact.category == "zoning_doc":
            boost += 8.5

    if re.search(r"quadrant|direction|compass|corner|frontage|ne|nw|se|sw|north|south|east|west", query_lower):
        if fid == "F-QUAD-BEST":
            boost += 8.5
        elif fact.category == "quadrant":
            boost += 6.0

    if re.search(r"populat|resident|density|worldpop|people|household|delivery|isochrone|catchment|radius|rider", query_lower):
        if fact.category in ("population", "catchment"):
            boost += 7.5
        elif topic == "delivery_ops":
            boost += 5.5

    if re.search(r"synergy|complementary|neighbor|bookstore|cinema|park", query_lower):
        if fid == "F-SCORE-SYNERGY" or fid == "F-COUNT-SYNERGY" or fid.startswith("F-DIST-SYNERGY-"):
            boost += 6.5

    if re.search(r"risk|warn|flag|downside", query_lower):
        if fact.category == "risk":
            boost += 7.0

    return boost


def retrieve_relevant_facts(
    ledger: FactLedger,
    *,
    query: str = "",
    intent: Literal["memo", "chat"] = "memo",
    max_facts: int = 24,
) -> List[GeoFact]:
    """Select the highest-relevance subset of GeoFacts from a FactLedger."""
    if max_facts <= 0 or not ledger.facts:
        return []

    if intent == "memo":
        return _select_memo_facts(ledger.facts, max_facts=max_facts)

    # Chat intent: BM25 lexical similarity + domain-intent routing, keeping F-SCORE-LVI pinned
    corpus_tokens = [
        _tokenize(
            f"{f.fact_id} {f.category} {f.statement} {f.evidence.label or ''} {f.source_ref}"
        )
        for f in ledger.facts
    ]
    bm25_scores = compute_bm25_scores(query, corpus_tokens)
    q_lower = query.lower()

    ranked: List[Tuple[float, int, GeoFact]] = []
    for idx, fact in enumerate(ledger.facts):
        score = bm25_scores[idx] * 2.5 + _intent_boost_for_fact(fact, q_lower)
        if fact.fact_id == "F-SCORE-LVI":
            score += 100.0
        elif fact.fact_id == "F-CATCHMENT":
            score += 0.5
        ranked.append((round(score, 6), idx, fact))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in ranked[:max_facts]]
