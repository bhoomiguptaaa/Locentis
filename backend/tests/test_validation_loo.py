from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest
from pydantic import ValidationError

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.models.validation_schemas import ValidationOutlet  # noqa: E402
from app.services import validation_loader  # noqa: E402
from app.services.validation_loader import (  # noqa: E402
    DEFAULT_OUTLETS_CSV,
    exclude_self_from_pois,
    load_pilot_osm_pois_for_outlet,
    load_validation_dataset,
    normalize_outlet_name,
)

HEADER = (
    "outlet_id,name,city_slug,lat,lng,business_category,service_mode,status,"
    "opened_year,closed_year,months_open,osm_id,audit_tier,verification_source,notes"
)


def _outlet(**overrides: Any) -> ValidationOutlet:
    payload: Dict[str, Any] = {
        "outlet_id": "LKO-900",
        "name": "Blue Tokai Coffee",
        "city_slug": "lucknow",
        "lat": 26.85,
        "lng": 80.95,
        "business_category": "cafe_fnb",
        "service_mode": "walk_in",
        "status": "operating",
        "opened_year": 2020,
        "closed_year": None,
        "months_open": 36,
        "osm_id": None,
        "audit_tier": "pilot_benchmark_seed",
        "verification_source": "field-survey",
        "notes": "",
    }
    payload.update(overrides)
    return ValidationOutlet.model_validate(payload)


def _poi(
    poi_id: str,
    name: str,
    lat: float,
    lng: float,
    bucket: str = "competitors",
) -> Dict[str, Any]:
    return {
        "id": poi_id,
        "name": name,
        "bucket": bucket,
        "osm_type": "amenity:cafe",
        "lat": lat,
        "lng": lng,
        "distance_m": 0.0,
    }


def _write_csv(path: Path, rows: List[str]) -> Path:
    path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def test_pilot_outlets_load_with_balanced_survivorship_and_unique_ids():
    outlet_ids = []
    with DEFAULT_OUTLETS_CSV.open(encoding="utf-8") as handle:
        header = handle.readline().strip().split(",")
        assert header[0] == "outlet_id"
        for line in handle:
            if line.strip() and not line.lstrip().startswith("#"):
                outlet_ids.append(line.split(",", 1)[0])

    outlets, summary = load_validation_dataset()
    assert 50 <= summary.total_outlets <= 100
    assert summary.total_outlets == 72
    assert len(set(outlet_ids)) == len(outlet_ids)
    assert len({o.outlet_id for o in outlets}) == len(outlets)

    assert set(summary.by_city.keys()) == {"lucknow", "jaipur"}
    assert summary.by_city["lucknow"]["total"] == 36
    assert summary.by_city["jaipur"]["total"] == 36

    assert summary.operating_count == 42
    assert summary.closed_count == 30
    assert 20.0 <= summary.closure_rate_pct <= 80.0
    assert summary.closure_rate_pct == pytest.approx(41.7, abs=0.1)

    assert summary.by_audit_tier == {"pilot_benchmark_seed": 72}
    assert summary.survivorship_warnings == []

    categories = set(summary.by_category.keys())
    assert {"cafe_fnb", "cloud_kitchen", "retail", "health_wellness", "quick_commerce"} <= categories

    matched = [o for o in outlets if o.osm_id]
    assert len(matched) >= 12


def test_schema_rejects_invalid_outlet_records(tmp_path: Path):
    with pytest.raises(ValidationError):
        _outlet(lat=48.8566, lng=2.3522)  # Paris is outside India geofence

    with pytest.raises(ValidationError):
        _outlet(status="operating", closed_year=2023)

    with pytest.raises(ValidationError):
        _outlet(status="closed", opened_year=2021, closed_year=2019)

    with pytest.raises(ValidationError):
        _outlet(business_category="spaceship_repair")

    # Duplicate outlet_id in a CSV must be rejected.
    rows = [
        "LKO-901,One Cafe,lucknow,26.85,80.95,cafe_fnb,walk_in,operating,2020,,36,,pilot_benchmark_seed,field-survey,ok",
        "LKO-901,Two Cafe,lucknow,26.86,80.96,cafe_fnb,walk_in,operating,2021,,24,,pilot_benchmark_seed,field-survey,dup",
    ]
    with pytest.raises(ValueError, match="Duplicate outlet_id"):
        load_validation_dataset(_write_csv(tmp_path / "dupes.csv", rows))


def test_survivorship_warnings_for_small_dataset_and_zero_closures(tmp_path: Path):
    rows = [
        "LKO-901,One Cafe,lucknow,26.85,80.95,cafe_fnb,walk_in,operating,2020,,36,,pilot_benchmark_seed,field-survey,ok",
        "JPR-901,Two Cafe,jaipur,26.91,75.78,cafe_fnb,walk_in,operating,2021,,24,,pilot_benchmark_seed,field-survey,ok",
    ]
    csv_path = _write_csv(tmp_path / "small.csv", rows)
    _, summary = load_validation_dataset(csv_path)

    assert summary.total_outlets == 2
    assert summary.closed_count == 0
    warnings = " ".join(summary.survivorship_warnings).lower()
    assert "fewer than 50" in warnings
    assert "0 closed outlets" in warnings


def test_exact_osm_id_exclusion_preserves_nearby_competitor():
    outlet = _outlet(lat=26.8479, lng=80.9478, osm_id="node/104", name="Cherry Tree Cafe")
    self_poi = _poi("node/104", "Cherry Tree Cafe", 26.8479, 80.9478)
    # ~80m due north; different name so only exact-ID rule can match the self POI.
    other_poi = _poi("node/1040", "Distant Diner", 26.84862, 80.9478)
    original = {"competitors": [self_poi, other_poi], "demand_anchors": [], "complementary": []}

    result = exclude_self_from_pois(outlet, original)

    assert result.excluded_count == 1
    assert result.excluded_poi_ids == ["node/104"]
    assert result.exclusion_reasons == ["exact_osm_id"]
    assert [p["id"] for p in result.filtered_pois["competitors"]] == ["node/1040"]


def test_renamed_outlet_within_60m_is_caught_by_name_and_proximity():
    outlet = _outlet(lat=26.85, lng=80.95, name="Blue Tokai Coffee")
    poi = _poi("node/777", "Blue Tokai Coffee Roasters", 26.85054, 80.95)  # ~60m north
    original = {"competitors": [poi], "demand_anchors": [], "complementary": []}

    result = exclude_self_from_pois(outlet, original)

    assert result.excluded_count == 1
    assert result.excluded_poi_ids == ["node/777"]
    assert result.exclusion_reasons == ["name_and_proximity"]
    assert result.filtered_pois["competitors"] == []
    assert normalize_outlet_name("Blue Tokai Coffee Roasters") == normalize_outlet_name(
        "Blue Tokai Coffee"
    )


def test_colocated_guard_catches_10m_poi_but_preserves_45m_neighbor():
    outlet = _outlet(lat=26.85, lng=80.95, name="Sunrise Cafe")
    # ~10m north: differently named point sitting on the outlet's doorstep.
    colocated = _poi("node/801", "Unnamed Cafe", 26.85009, 80.95)
    # ~45m north: genuine neighboring competitor with a different name.
    neighbor = _poi("node/802", "Moonlight Bistro", 26.850405, 80.95)
    original = {
        "competitors": [colocated, neighbor],
        "demand_anchors": [],
        "complementary": [],
    }

    result = exclude_self_from_pois(outlet, original)

    assert result.excluded_count == 1
    assert result.excluded_poi_ids == ["node/801"]
    assert result.exclusion_reasons == ["co_located_same_category"]
    assert [p["id"] for p in result.filtered_pois["competitors"]] == ["node/802"]


def test_exclusion_does_not_mutate_input_buckets():
    outlet = _outlet(lat=26.8479, lng=80.9478, osm_id="node/104", name="Cherry Tree Cafe")
    original: Dict[str, List[Dict[str, Any]]] = {
        "competitors": [
            _poi("node/104", "Cherry Tree Cafe", 26.8479, 80.9478),
            _poi("node/1040", "Distant Diner", 26.84862, 80.9478),
        ],
        "demand_anchors": [_poi("node/105", "Anchor", 26.85, 80.95, bucket="demand_anchors")],
        "complementary": [],
    }
    snapshot = copy.deepcopy(original)

    result = exclude_self_from_pois(outlet, original)

    assert original == snapshot
    assert result.filtered_pois is not original
    assert result.filtered_pois["competitors"] is not original["competitors"]
    assert result.filtered_pois["demand_anchors"] == original["demand_anchors"]


def test_load_pilot_osm_pois_for_outlet_excludes_snapshot_self_pois(monkeypatch):
    monkeypatch.setattr(validation_loader, "is_postgis_enabled", lambda: False)
    outlets, _ = load_validation_dataset()
    by_osm = {o.osm_id: o for o in outlets if o.osm_id}

    lucknow_outlet = by_osm["snapshot/lucknow/node/104"]
    lko_pois, lko_result = load_pilot_osm_pois_for_outlet(lucknow_outlet)
    assert lko_result.excluded_count >= 1
    assert "exact_osm_id" in lko_result.exclusion_reasons
    all_ids = {
        str(poi["id"])
        for bucket in lko_pois.values()
        for poi in bucket
    }
    assert lucknow_outlet.osm_id not in all_ids

    jaipur_outlet = by_osm["snapshot/jaipur/node/203"]
    jpr_pois, jpr_result = load_pilot_osm_pois_for_outlet(jaipur_outlet)
    assert jpr_result.excluded_count >= 1
    assert "exact_osm_id" in jpr_result.exclusion_reasons
    all_jpr_ids = {
        str(poi["id"])
        for bucket in jpr_pois.values()
        for poi in bucket
    }
    assert jaipur_outlet.osm_id not in all_jpr_ids
