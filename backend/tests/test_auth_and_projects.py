from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db import postgis_store  # noqa: E402
from app.db.shortlist_store import init_shortlist_table  # noqa: E402
from app.main import app  # noqa: E402
from app.models.auth_schemas import ProjectCreateRequest  # noqa: E402
from app.services.auth_service import (  # noqa: E402
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services.rate_limiter import reset_ai_rate_limiter  # noqa: E402
from app.services.scoring_service import score_site  # noqa: E402


def _build_sample_site_payload(city_name: str = "Lucknow", lat: float = 26.8467, lng: float = 80.9462):
    pois = {
        "competitors": [
            {
                "id": "node/c1",
                "name": "Sample Rival",
                "bucket": "competitors",
                "osm_type": "amenity:cafe",
                "lat": lat + 0.002,
                "lng": lng + 0.002,
                "distance_m": 250.0,
            }
        ],
        "demand_anchors": [
            {
                "id": "node/a1",
                "name": "Sample Metro",
                "bucket": "demand_anchors",
                "osm_type": "railway:station",
                "lat": lat + 0.001,
                "lng": lng - 0.001,
                "distance_m": 160.0,
            }
        ],
        "complementary": [],
    }
    scoring = score_site(
        lat=lat,
        lng=lng,
        radius_m=1000,
        business_category="cafe_fnb",
        pois=pois,
        city_name=city_name,
    )
    return {
        "location": {"lat": lat, "lng": lng, "city_name": city_name},
        "radius_m": 1000,
        "business_category": "cafe_fnb",
        "cache_hit": False,
        "data_source": "test-fixture",
        "counts": {"competitors": 1, "demand_anchors": 1, "complementary": 0, "total": 2},
        "pois": pois,
        "scoring": scoring.model_dump(),
    }


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-key-2026")
    monkeypatch.setenv("LOCENTIS_DB_PATH", str(tmp_path / "auth_projects_test.db"))
    reset_ai_rate_limiter()
    with TestClient(app) as test_client:
        yield test_client
    reset_ai_rate_limiter()


def test_password_hashing_and_jwt_helpers(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JWT_SECRET", "unit-test-secret")
    pw_hash = hash_password("SecurePass#2026")
    assert pw_hash.startswith("pbkdf2_sha256$200000$")
    assert verify_password("SecurePass#2026", pw_hash) is True
    assert verify_password("WrongPass#2026", pw_hash) is False
    assert verify_password("SecurePass#2026", "bad-hash-format") is False

    token, ttl = create_access_token("user-123", "a@example.com", "Alice", expires_in_seconds=3600)
    assert ttl == 3600
    claims = decode_access_token(token)
    assert claims["sub"] == "user-123"
    assert claims["email"] == "a@example.com"
    assert claims["name"] == "Alice"

    # Tampered signature rejected
    header_b64, payload_b64, sig_b64 = token.split(".")
    flipped_sig = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]
    with pytest.raises(ValueError, match="signature"):
        decode_access_token(f"{header_b64}.{payload_b64}.{flipped_sig}")

    # Expired token rejected
    expired_token, _ = create_access_token(
        "user-123",
        "a@example.com",
        "Alice",
        expires_in_seconds=-10,
    )
    with pytest.raises(ValueError, match="expired"):
        decode_access_token(expired_token)


def test_auth_register_login_and_me_flow(client: TestClient):
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "name": "  Aarav Mehta  ",
            "email": "AARAV@Example.com ",
            "password": "Password123!",
        },
    )
    assert reg_res.status_code == 201
    reg_data = reg_res.json()
    assert reg_data["token_type"] == "bearer"
    assert reg_data["user"]["name"] == "Aarav Mehta"
    assert reg_data["user"]["email"] == "aarav@example.com"
    token = reg_data["access_token"]

    # Duplicate email returns 409
    dup_res = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Another Aarav",
            "email": "aarav@example.com",
            "password": "Password123!",
        },
    )
    assert dup_res.status_code == 409

    # Wrong password returns 401
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "aarav@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Valid login returns Bearer JWT
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "AARAV@example.com", "password": "Password123!"},
    )
    assert login_res.status_code == 200
    login_token = login_res.json()["access_token"]

    # /me with valid token succeeds; without or malformed fails with 401
    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {login_token}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["id"] == reg_data["user"]["id"]

    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Basic abcdef"},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}tampered"},
        ).status_code
        == 401
    )


def test_project_crud_and_legacy_sqlite_migration(tmp_path: Path, client: TestClient):
    # Verify legacy saved_sites schema (without user_id / project_id) migrates safely
    legacy_db = tmp_path / "legacy.db"
    with sqlite3.connect(str(legacy_db)) as conn:
        conn.execute(
            """
            CREATE TABLE saved_sites (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                city_name TEXT NOT NULL,
                lat REAL NOT NULL,
                lng REAL NOT NULL,
                radius_m INTEGER NOT NULL,
                business_category TEXT NOT NULL,
                viability_score REAL NOT NULL,
                grade TEXT NOT NULL,
                estimated_rent_mid REAL NOT NULL,
                break_even_orders_day REAL NOT NULL,
                payback_months REAL,
                analysis_json TEXT NOT NULL,
                economics_json TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    init_shortlist_table(legacy_db)
    with sqlite3.connect(str(legacy_db)) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(saved_sites)").fetchall()}
    assert {"user_id", "project_id"}.issubset(cols)

    # Register user and inspect starter Default Workspace project
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Priya Nair",
            "email": "priya@locentis.in",
            "password": "Password123!",
        },
    )
    assert reg_res.status_code == 201
    headers = {"Authorization": f"Bearer {reg_res.json()['access_token']}"}

    list_res = client.get("/api/v1/projects", headers=headers)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["projects"][0]["name"] == "Default Workspace"

    # Create, Get, Patch, Delete project
    create_res = client.post(
        "/api/v1/projects",
        headers=headers,
        json={
            "name": "Jaipur QSR Expansion",
            "description": "Shortlist for high-density delivery hubs",
            "city_slug": "jaipur",
            "default_category": "cloud_kitchen",
            "target_monthly_rent_inr": 45000,
        },
    )
    assert create_res.status_code == 201
    project = create_res.json()
    project_id = project["id"]
    assert project["city_slug"] == "jaipur"
    assert project["site_count"] == 0

    get_res = client.get(f"/api/v1/projects/{project_id}", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["name"] == "Jaipur QSR Expansion"

    patch_res = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=headers,
        json={"name": "Jaipur Cloud Kitchens Q1", "target_monthly_rent_inr": 50000},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "Jaipur Cloud Kitchens Q1"
    assert patch_res.json()["target_monthly_rent_inr"] == 50000.0

    del_res = client.delete(f"/api/v1/projects/{project_id}", headers=headers)
    assert del_res.status_code == 204
    assert client.get(f"/api/v1/projects/{project_id}", headers=headers).status_code == 404


def test_strict_multi_tenant_and_guest_isolation(client: TestClient):
    # 1. Guest saves a site without auth
    guest_save = client.post(
        "/api/v1/shortlist",
        json={
            "label": "Guest Hazratganj Cafe",
            "site_analysis": _build_sample_site_payload("Lucknow"),
        },
    )
    assert guest_save.status_code == 201
    guest_site_id = guest_save.json()["id"]
    assert guest_save.json()["user_id"] is None

    guest_list = client.get("/api/v1/shortlist")
    assert guest_list.status_code == 200
    assert [s["id"] for s in guest_list.json()] == [guest_site_id]

    # 2. Register User A and User B
    user_a = client.post(
        "/api/v1/auth/register",
        json={"name": "User A", "email": "usera@example.com", "password": "Password123!"},
    ).json()
    user_b = client.post(
        "/api/v1/auth/register",
        json={"name": "User B", "email": "userb@example.com", "password": "Password123!"},
    ).json()
    headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    # User A does NOT see Guest site
    assert client.get("/api/v1/shortlist", headers=headers_a).json() == []

    # 3. User A creates a project and shortlists two discovered H3 hexes into it
    proj_a = client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={
            "name": "Lucknow Cloud Kitchens",
            "city_slug": "lucknow",
            "default_category": "cloud_kitchen",
            "target_monthly_rent_inr": 40000,
        },
    ).json()
    proj_a_id = proj_a["id"]

    discover_res = client.post(
        "/api/v1/discovery/search",
        json={"city_slug": "lucknow", "business_category": "cloud_kitchen"},
    )
    assert discover_res.status_code == 200
    hex_1, hex_2 = discover_res.json()["top_areas"][:2]

    hex_save_1 = client.post(
        "/api/v1/discovery/shortlist-hex",
        headers=headers_a,
        json={
            "hex_id": hex_1["hex_id"],
            "city_slug": "lucknow",
            "business_category": "cloud_kitchen",
            "project_id": proj_a_id,
        },
    )
    assert hex_save_1.status_code == 201
    site_a1 = hex_save_1.json()
    assert site_a1["user_id"] == user_a["user"]["id"]
    assert site_a1["project_id"] == proj_a_id

    # Project site_count increments to 1
    proj_a_after_one = client.get(f"/api/v1/projects/{proj_a_id}", headers=headers_a).json()
    assert proj_a_after_one["site_count"] == 1

    # Filtered User A shortlist returns site_a1
    filtered_a = client.get(
        f"/api/v1/shortlist?project_id={proj_a_id}",
        headers=headers_a,
    )
    assert filtered_a.status_code == 200
    assert [s["id"] for s in filtered_a.json()] == [site_a1["id"]]

    # Guest does NOT see User A's shortlisted hex
    guest_list_after = client.get("/api/v1/shortlist").json()
    assert [s["id"] for s in guest_list_after] == [guest_site_id]

    # User B cannot read/update/delete User A's project or save/view/delete User A's site
    assert client.get(f"/api/v1/projects/{proj_a_id}", headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/api/v1/projects/{proj_a_id}",
            headers=headers_b,
            json={"name": "Hijacked"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/projects/{proj_a_id}", headers=headers_b).status_code == 404
    assert (
        client.get(
            f"/api/v1/shortlist?project_id={proj_a_id}",
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/shortlist",
            headers=headers_b,
            json={
                "label": "Cross-Tenant Injection",
                "project_id": proj_a_id,
                "site_analysis": _build_sample_site_payload("Lucknow"),
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/discovery/shortlist-hex",
            headers=headers_b,
            json={
                "hex_id": hex_2["hex_id"],
                "city_slug": "lucknow",
                "business_category": "cloud_kitchen",
                "project_id": proj_a_id,
            },
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/shortlist/{site_a1['id']}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/shortlist/{site_a1['id']}").status_code == 404

    # Cross-tenant /api/v1/shortlist/compare is blocked with 404
    site_b_res = client.post(
        "/api/v1/shortlist",
        headers=headers_b,
        json={
            "label": "User B Site",
            "site_analysis": _build_sample_site_payload("Jaipur", 26.9124, 75.7873),
        },
    )
    assert site_b_res.status_code == 201
    site_b_id = site_b_res.json()["id"]
    assert (
        client.post(
            "/api/v1/shortlist/compare",
            headers=headers_b,
            json={"site_ids": [site_b_id, site_a1["id"]]},
        ).status_code
        == 404
    )

    # Deleting project A unassigns site_a1 while preserving it under User A's shortlist
    assert client.delete(f"/api/v1/projects/{proj_a_id}", headers=headers_a).status_code == 204
    user_a_sites = client.get("/api/v1/shortlist", headers=headers_a).json()
    assert len(user_a_sites) == 1
    assert user_a_sites[0]["id"] == site_a1["id"]
    assert user_a_sites[0]["project_id"] is None


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires live PostGIS")
def test_live_postgis_users_and_projects_roundtrip(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", dsn)
    postgis_store.close_postgis_pool()

    email = "pg-test-user@locentis.in"
    user_id = None

    try:
        postgis_store.init_postgis_pool(dsn=dsn, initialize_schema=True)
        user = postgis_store.pg_create_user(
            name="PG Integration User",
            email=email,
            password_hash=hash_password("PostgisPass123!"),
        )
        user_id = user.id
        fetched = postgis_store.pg_get_user_by_email(email)
        assert fetched is not None and fetched["id"] == user_id

        project = postgis_store.pg_create_project(
            user_id=user_id,
            req=ProjectCreateRequest(
                name="PG Lucknow Pilot",
                city_slug="lucknow",
                default_category="cafe_fnb",
            ),
        )
        listed = postgis_store.pg_list_projects(user_id)
        assert [p.id for p in listed] == [project.id]
        assert postgis_store.pg_delete_project(project.id, user_id) is True
    finally:
        try:
            if user_id:
                pool = postgis_store.get_postgis_pool()
                with pool.connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM projects WHERE user_id = %s;", (user_id,))
                        cur.execute("DELETE FROM users WHERE id = %s;", (user_id,))
                    conn.commit()
        finally:
            postgis_store.close_postgis_pool()
