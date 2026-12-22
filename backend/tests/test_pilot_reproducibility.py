from __future__ import annotations

import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import main as app_main  # noqa: E402
from app.db import postgis_store  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import spatial as spatial_router  # noqa: E402
from app.services.pilot_cities import PILOT_CITIES  # noqa: E402
from scripts.ingest_geofabrik import (  # noqa: E402
    DEFAULT_SNAPSHOT_DIR,
    ingest_snapshot_file,
)


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires live PostGIS")
def test_lucknow_and_jaipur_live_postgis_reproducibility_and_speed(
    monkeypatch: pytest.MonkeyPatch,
):
    dsn = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", dsn)
    postgis_store.close_postgis_pool()

    async def forbid_overpass(*_args, **_kwargs):
        raise AssertionError("Overpass must not be called for ingested pilot cities")

    monkeypatch.setattr(spatial_router, "fetch_spatial_pois", forbid_overpass)

    try:
        postgis_store.init_postgis_pool(dsn=dsn, initialize_schema=True)
        postgis_store.init_postgis_schema()

        lucknow_count = ingest_snapshot_file(
            snapshot_path=DEFAULT_SNAPSHOT_DIR / "lucknow.json",
            city_slug="lucknow",
            city_bbox=PILOT_CITIES["lucknow"]["bbox"],
        )
        jaipur_count = ingest_snapshot_file(
            snapshot_path=DEFAULT_SNAPSHOT_DIR / "jaipur.json",
            city_slug="jaipur",
            city_bbox=PILOT_CITIES["jaipur"]["bbox"],
        )
        assert lucknow_count >= 40
        assert jaipur_count >= 40

        pilot_scan_targets: List[Dict[str, Any]] = [
            {
                "lat": 26.8467,
                "lng": 80.9462,
                "radius_m": 1000,
                "business_category": "cafe_fnb",
                "city_name": "Lucknow",
            },
            {
                "lat": 26.9124,
                "lng": 75.7873,
                "radius_m": 1000,
                "business_category": "cafe_fnb",
                "city_name": "Jaipur",
            },
        ]

        with TestClient(app) as client:
            cov_resp = client.get("/api/v1/spatial/coverage")
            assert cov_resp.status_code == 200
            coverage = cov_resp.json()
            assert coverage["postgis_enabled"] is True
            by_slug = {c["slug"]: c for c in coverage["pilot_cities"]}
            assert by_slug["lucknow"]["ready"] is True
            assert by_slug["lucknow"]["ingested_poi_count"] >= 40
            assert by_slug["jaipur"]["ready"] is True
            assert by_slug["jaipur"]["ingested_poi_count"] >= 40

            for target in pilot_scan_targets:
                responses = []
                latencies_ms = []

                for _ in range(5):
                    start = time.perf_counter()
                    resp = client.post("/api/v1/spatial/analyze", json=target)
                    elapsed_ms = (time.perf_counter() - start) * 1000.0
                    latencies_ms.append(elapsed_ms)

                    assert resp.status_code == 200
                    body = resp.json()
                    assert body["data_source"] == "postgis-geofabrik"
                    assert body["cache_hit"] is True
                    responses.append(body)

                baseline = responses[0]
                assert baseline["counts"]["total"] > 0

                for repeat in responses[1:]:
                    assert repeat["scoring"]["viability_score"] == baseline["scoring"]["viability_score"]
                    assert repeat["scoring"]["grade"] == baseline["scoring"]["grade"]
                    assert (
                        repeat["scoring"]["factor_breakdown"]["sub_scores"]
                        == baseline["scoring"]["factor_breakdown"]["sub_scores"]
                    )
                    assert repeat["counts"] == baseline["counts"]
                    assert repeat["scoring"]["quadrants"] == baseline["scoring"]["quadrants"]
                    assert repeat["pois"] == baseline["pois"]

                median_repeat_ms = statistics.median(latencies_ms[1:])
                assert median_repeat_ms < 100.0, (
                    f"Expected median repeat latency <100ms for {target['city_name']}, "
                    f"got {median_repeat_ms:.2f}ms"
                )
    finally:
        postgis_store.close_postgis_pool()
