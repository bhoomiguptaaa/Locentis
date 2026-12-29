from __future__ import annotations

import os
import sys
from pathlib import Path

import h3
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db import postgis_store  # noqa: E402
from app.db.h3_store import (  # noqa: E402
    get_h3_coverage_stats,
    get_hex_score_by_id,
    query_hex_scores,
)
from app.models.schemas import INDIA_LAT_MAX, INDIA_LAT_MIN, INDIA_LNG_MAX, INDIA_LNG_MIN  # noqa: E402
from app.services.h3_grid_service import (  # noqa: E402
    generate_city_hex_ids,
    get_hex_area_sqkm,
    hex_to_geojson_polygon,
    precompute_city_grid,
)
from app.services.pilot_cities import PILOT_CITIES, is_point_in_bbox  # noqa: E402
from scripts import precompute_h3_grid as precompute_cli  # noqa: E402


@pytest.mark.parametrize("city_slug", ["lucknow", "jaipur"])
def test_generate_city_hex_ids_valid_and_deterministic(city_slug: str):
    hex_ids_first = generate_city_hex_ids(city_slug, resolution=8)
    hex_ids_second = generate_city_hex_ids(city_slug, resolution=8)

    assert hex_ids_first == hex_ids_second
    assert len(hex_ids_first) >= 40
    assert len(hex_ids_first) == len(set(hex_ids_first))

    bbox = PILOT_CITIES[city_slug]["bbox"]
    for hex_id in hex_ids_first:
        assert h3.is_valid_cell(hex_id)
        assert h3.get_resolution(hex_id) == 8
        lat, lng = h3.cell_to_latlng(hex_id)
        assert is_point_in_bbox(float(lat), float(lng), bbox)


def test_hex_to_geojson_polygon_and_cell_area():
    hex_ids = generate_city_hex_ids("lucknow", resolution=8)
    sample_hex = hex_ids[0]
    poly = hex_to_geojson_polygon(sample_hex)

    assert poly["type"] == "Polygon"
    assert isinstance(poly["coordinates"], list)
    assert len(poly["coordinates"]) == 1
    ring = poly["coordinates"][0]
    assert len(ring) >= 7
    assert ring[0] == ring[-1]

    for pt in ring:
        lng, lat = pt
        assert INDIA_LNG_MIN <= lng <= INDIA_LNG_MAX
        assert INDIA_LAT_MIN <= lat <= INDIA_LAT_MAX

    area_sqkm = get_hex_area_sqkm(sample_hex)
    assert 0.3 <= area_sqkm <= 1.2


def test_precompute_city_grid_sqlite_roundtrip_and_idempotency(tmp_path: Path):
    db_path = tmp_path / "test_h3.db"
    summary_1 = precompute_city_grid(
        "lucknow",
        categories=["cafe_fnb", "cloud_kitchen"],
        resolution=8,
        db_path=db_path,
    )

    assert summary_1.city_slug == "lucknow"
    assert summary_1.resolution == 8
    assert summary_1.hex_count >= 40
    assert summary_1.categories_computed == ["cafe_fnb", "cloud_kitchen"]
    assert summary_1.total_records_stored == summary_1.hex_count * 2
    assert summary_1.duration_ms > 0.0

    cafe_rows = query_hex_scores(
        city_slug="lucknow",
        business_category="cafe_fnb",
        service_mode="walk_in",
        db_path=db_path,
    )
    kitchen_rows = query_hex_scores(
        city_slug="lucknow",
        business_category="cloud_kitchen",
        service_mode="delivery",
        db_path=db_path,
    )

    assert len(cafe_rows) == summary_1.hex_count
    assert len(kitchen_rows) == summary_1.hex_count

    # Verify descending viability order and deterministic hex tie-breaking
    cafe_scores = [row.viability_score for row in cafe_rows]
    assert cafe_scores == sorted(cafe_scores, reverse=True)

    # Unique, readable locality labels across the city grid
    locality_labels = [row.locality_label for row in cafe_rows]
    assert len(locality_labels) == len(set(locality_labels))

    for row in cafe_rows:
        assert 2 <= len(row.reasons) <= 4
        assert 1 <= len(row.risks) <= 3
        assert row.locality_label.strip()
        assert row.default_area_sqft > 0
        assert row.estimated_monthly_rent_inr == round(
            row.estimated_rent_mid * row.default_area_sqft, 2
        )
        assert row.estimated_monthly_rent_inr > 0.0
        assert row.boundary_geojson["type"] == "Polygon"

    # Lookup by hex_id returns the exact record
    top_hex = cafe_rows[0]
    fetched = get_hex_score_by_id(
        hex_id=top_hex.hex_id,
        business_category="cafe_fnb",
        service_mode="walk_in",
        db_path=db_path,
    )
    assert fetched is not None
    assert fetched.hex_id == top_hex.hex_id
    assert fetched.viability_score == top_hex.viability_score

    # Cafe (walk-in) vs Cloud Kitchen (delivery) differ on the same hexes
    cafe_by_hex = {row.hex_id: row.viability_score for row in cafe_rows}
    kitchen_by_hex = {row.hex_id: row.viability_score for row in kitchen_rows}
    differing_hexes = [
        h_id for h_id in cafe_by_hex if cafe_by_hex[h_id] != kitchen_by_hex[h_id]
    ]
    assert len(differing_hexes) >= 10
    assert [r.hex_id for r in cafe_rows[:10]] != [r.hex_id for r in kitchen_rows[:10]]

    # Re-running precomputation overwrites idempotently without duplicating rows
    summary_2 = precompute_city_grid(
        "lucknow",
        categories=["cafe_fnb", "cloud_kitchen"],
        resolution=8,
        db_path=db_path,
    )
    assert summary_2.total_records_stored == summary_1.total_records_stored
    coverage = get_h3_coverage_stats(db_path=db_path)
    assert coverage["lucknow"]["hex_count"] == summary_1.hex_count
    assert coverage["lucknow"]["total_rows"] == summary_1.hex_count * 2

    cafe_rows_after = query_hex_scores(
        city_slug="lucknow",
        business_category="cafe_fnb",
        service_mode="walk_in",
        db_path=db_path,
    )
    assert [r.hex_id for r in cafe_rows_after] == [r.hex_id for r in cafe_rows]
    assert [r.viability_score for r in cafe_rows_after] == cafe_scores


def test_precompute_cli_writes_temp_sqlite_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    temp_db = tmp_path / "cli_h3.db"
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(temp_db))
    monkeypatch.delenv("DATABASE_URL", raising=False)

    exit_code = precompute_cli.main(
        ["--city", "jaipur", "--category", "cafe_fnb", "--resolution", "8"]
    )
    assert exit_code == 0

    stdout = capsys.readouterr().out
    assert "City: JAIPUR" in stdout
    assert "Top 3 for cafe_fnb" in stdout

    coverage = get_h3_coverage_stats()
    assert "jaipur" in coverage
    assert coverage["jaipur"]["hex_count"] >= 40
    assert coverage["jaipur"]["total_rows"] == coverage["jaipur"]["hex_count"]


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires live PostGIS")
def test_live_postgis_h3_hex_scores_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    dsn = os.environ["TEST_DATABASE_URL"]
    test_city_slug = "test_lucknow_pg"
    scratch_db = tmp_path / "pg_fixture.db"

    # Build 5 realistic HexScoreRecord objects locally without mutating PostGIS yet
    precompute_city_grid(
        "lucknow",
        categories=["cafe_fnb"],
        resolution=8,
        db_path=scratch_db,
    )
    sample_rows = query_hex_scores("lucknow", "cafe_fnb", db_path=scratch_db)[:5]
    test_rows = [
        rec.model_copy(
            update={
                "city_slug": test_city_slug,
                "hex_id": f"testpg_{rec.hex_id}",
            }
        )
        for rec in sample_rows
    ]
    assert len(test_rows) == 5

    monkeypatch.setenv("DATABASE_URL", dsn)
    postgis_store.close_postgis_pool()

    try:
        postgis_store.init_postgis_pool(dsn=dsn, initialize_schema=True)
        inserted = postgis_store.pg_upsert_hex_scores(test_rows)
        assert inserted == 5

        queried = postgis_store.pg_query_hex_scores(
            city_slug=test_city_slug,
            business_category="cafe_fnb",
            service_mode="walk_in",
        )
        assert len(queried) == 5
        assert [r.viability_score for r in queried] == sorted(
            [r.viability_score for r in queried],
            reverse=True,
        )
        single = postgis_store.pg_get_hex_score_by_id(
            hex_id=queried[0].hex_id,
            business_category="cafe_fnb",
            service_mode="walk_in",
        )
        assert single is not None
        assert single.hex_id == queried[0].hex_id
        stats = postgis_store.pg_get_h3_coverage_stats()
        assert stats[test_city_slug]["hex_count"] == 5
    finally:
        try:
            pool = postgis_store.get_postgis_pool()
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM h3_hex_scores WHERE city_slug = %s;",
                        (test_city_slug,),
                    )
                conn.commit()
        finally:
            postgis_store.close_postgis_pool()
