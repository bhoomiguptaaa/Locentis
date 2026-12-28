from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.models.geo_semantic_schemas import (
    EvidenceAnchor,
    GeoFact,
    GroundingAudit,
    RejectedClaim,
    VerifiedClaim,
)

# Strip cited ID tokens and OSM refs before scanning prose numbers.
_FACT_DOC_ID_RE = re.compile(r"\b(?:F|DOC)(?:-[A-Z0-9]+)+\b")
_OSM_REF_RE = re.compile(
    r"\b(?:osm:)?(?:snapshot/[a-z_]+/)?(?:node|way|relation)/[0-9]+\b",
    re.IGNORECASE,
)
_TIER_LABEL_RE = re.compile(r"\bTier-[0-9]+\b", re.IGNORECASE)
_SCORE_DENOM_RE = re.compile(r"(?<=[0-9])/100(?![0-9])(?!\.[0-9])")
_ROADMAP_DAY_RE = re.compile(
    r"\b(?:days?\s*[0-9]+\s*(?:-|–|to)\s*[0-9]+|[0-9]+-days?)\b",
    re.IGNORECASE,
)

# Match Indian comma-grouped, international comma-grouped, or plain decimal numbers
# with an optional leading minus sign when clearly acting as unary negative.
_NUMERIC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?:(?<=^)|(?<=[\s(\[:,=]))?"
    r"(-)?\+?"
    r"(?:₹\s*)?"
    r"([0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)"
)


def extract_numeric_tokens(
    text: str,
    *,
    allow_roadmap_days: bool = False,
) -> List[float]:
    """Extract numeric tokens cleanly from Indian currency, comma, percent, and unit text."""
    if not text:
        return []

    cleaned = _FACT_DOC_ID_RE.sub(" ", text)
    cleaned = _OSM_REF_RE.sub(" ", cleaned)
    cleaned = _TIER_LABEL_RE.sub(" ", cleaned)
    cleaned = _SCORE_DENOM_RE.sub("", cleaned)
    if allow_roadmap_days:
        cleaned = _ROADMAP_DAY_RE.sub(" ", cleaned)

    tokens: List[float] = []
    seen = set()

    # Custom scan ensuring unary '-' is NOT captured inside ranges like '3-6' or '₹122-190'
    for match in re.finditer(
        r"(?<![A-Za-z0-9_.])(-(?=[0-9]))?([0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)",
        cleaned,
    ):
        neg_sign, raw_num = match.group(1), match.group(2)
        if neg_sign is not None and match.start() > 0:
            prev_ch = cleaned[match.start() - 1]
            # Treat dash after digit, letter, rupee, or en-dash/range context cleanly:
            if prev_ch not in (" ", "\t", "\n", "(", "[", ":", "=", ","):
                neg_sign = None

        normalized = raw_num.replace(",", "")
        try:
            value = float(normalized)
        except ValueError:
            continue
        if neg_sign is not None:
            value = -value
        if not math.isfinite(value):
            continue
        rounded = round(value, 4)
        if rounded not in seen:
            seen.add(rounded)
            tokens.append(rounded)

    return tokens


def _authorized_tokens_from_facts(facts: Sequence[GeoFact]) -> List[float]:
    authorized: List[float] = []
    seen = set()
    for fact in facts:
        for tok in fact.numeric_tokens:
            if not math.isfinite(tok):
                continue
            r_tok = round(float(tok), 4)
            if r_tok not in seen:
                seen.add(r_tok)
                authorized.append(r_tok)
            if r_tok < 0:
                abs_tok = round(abs(r_tok), 4)
                if abs_tok not in seen:
                    seen.add(abs_tok)
                    authorized.append(abs_tok)
    return authorized


def _is_number_authorized(value: float, authorized: Sequence[float]) -> bool:
    for auth in authorized:
        if (value < 0) != (auth < 0) and not (value == 0.0 and auth == 0.0):
            continue
        tol = max(0.15, abs(auth) * 0.005)
        if abs(value - auth) <= tol:
            return True
    return False


def _dedupe_evidence_anchors(facts: Sequence[GeoFact]) -> List[EvidenceAnchor]:
    anchors: List[EvidenceAnchor] = []
    seen: set = set()
    for fact in facts:
        anchor = fact.evidence
        key = (
            anchor.target_type,
            anchor.lat,
            anchor.lng,
            tuple(anchor.poi_ids),
            anchor.quadrant,
            anchor.label,
        )
        if key not in seen:
            seen.add(key)
            anchors.append(anchor)
    return anchors


def verify_single_claim(
    text: str,
    cited_fact_ids: Sequence[str],
    fact_map: Dict[str, GeoFact],
    section: str,
    claim_id: str,
    *,
    allow_roadmap_days: bool = False,
) -> Tuple[Optional[VerifiedClaim], Optional[RejectedClaim]]:
    """Validate one claim against its cited GeoFacts under strict numeric and ID rules."""
    cleaned_text = (text or "").strip()
    cleaned_ids: List[str] = []
    seen_ids = set()
    for fid in cited_fact_ids:
        norm = str(fid).strip()
        if norm and norm not in seen_ids:
            seen_ids.add(norm)
            cleaned_ids.append(norm)

    if not cleaned_text:
        return None, RejectedClaim(
            section=section,
            text="",
            cited_fact_ids=cleaned_ids,
            reason="rejected_empty",
            unmatched_numbers=[],
            detail="Claim text was empty.",
        )

    if not cleaned_ids:
        return None, RejectedClaim(
            section=section,
            text=cleaned_text,
            cited_fact_ids=[],
            reason="rejected_missing_citation",
            unmatched_numbers=extract_numeric_tokens(
                cleaned_text, allow_roadmap_days=allow_roadmap_days
            ),
            detail="Claim has zero cited fact_ids.",
        )

    unknown_ids = [fid for fid in cleaned_ids if fid not in fact_map]
    if unknown_ids:
        return None, RejectedClaim(
            section=section,
            text=cleaned_text,
            cited_fact_ids=cleaned_ids,
            reason="rejected_unknown_fact_id",
            unmatched_numbers=[],
            detail=f"Unknown or unretrieved fact ID(s): {', '.join(unknown_ids)}.",
        )

    cited_facts = [fact_map[fid] for fid in cleaned_ids]
    authorized_nums = _authorized_tokens_from_facts(cited_facts)
    extracted_nums = extract_numeric_tokens(
        cleaned_text, allow_roadmap_days=allow_roadmap_days
    )

    unmatched = [
        num for num in extracted_nums if not _is_number_authorized(num, authorized_nums)
    ]
    if unmatched:
        return None, RejectedClaim(
            section=section,
            text=cleaned_text,
            cited_fact_ids=cleaned_ids,
            reason="rejected_ungrounded_number",
            unmatched_numbers=unmatched,
            detail=(
                f"Ungrounded numeric value(s) {unmatched} not authorized by cited facts "
                f"{cleaned_ids}."
            ),
        )

    verified = VerifiedClaim(
        claim_id=claim_id,
        section=section,
        text=cleaned_text,
        fact_ids=cleaned_ids,
        evidence=_dedupe_evidence_anchors(cited_facts),
        verified=True,
        status="verified",
    )
    return verified, None


def verify_claim_batch(
    raw_claims: Sequence[Dict[str, Any]],
    fact_map: Dict[str, GeoFact],
    *,
    allow_roadmap_days: bool = False,
) -> Tuple[List[VerifiedClaim], List[RejectedClaim], GroundingAudit]:
    """Verify a batch of raw claim specs and emit verified, rejected, and GroundingAudit."""
    verified_claims: List[VerifiedClaim] = []
    rejected_claims: List[RejectedClaim] = []
    cited_fact_ids: List[str] = []
    cited_seen = set()

    for idx, item in enumerate(raw_claims, start=1):
        section = str(item.get("section", "general")).strip() or "general"
        text = str(item.get("text", "") or "")
        raw_ids = item.get("fact_ids")
        fact_ids = (
            [str(fid) for fid in raw_ids]
            if isinstance(raw_ids, (list, tuple))
            else []
        )
        claim_id = str(item.get("claim_id") or f"C-{idx}")

        verified, rejected = verify_single_claim(
            text=text,
            cited_fact_ids=fact_ids,
            fact_map=fact_map,
            section=section,
            claim_id=claim_id,
            allow_roadmap_days=allow_roadmap_days,
        )
        if verified is not None:
            verified_claims.append(verified)
            for fid in verified.fact_ids:
                if fid not in cited_seen:
                    cited_seen.add(fid)
                    cited_fact_ids.append(fid)
        elif rejected is not None:
            rejected_claims.append(rejected)

    total_checked = len(raw_claims)
    unsupported_rate = (
        round((len(rejected_claims) / float(total_checked)) * 100.0, 1)
        if total_checked > 0
        else 0.0
    )

    audit = GroundingAudit(
        total_claims_checked=total_checked,
        verified_claims_count=len(verified_claims),
        rejected_claims_count=len(rejected_claims),
        unsupported_claim_rate_pct=unsupported_rate,
        retrieved_fact_ids=list(fact_map.keys()),
        cited_fact_ids=cited_fact_ids,
        rejected_claims=rejected_claims,
    )
    return verified_claims, rejected_claims, audit
