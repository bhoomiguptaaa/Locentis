from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.db.postgis_store import (
    init_postgis_pool,
    is_postgis_enabled,
    pg_create_project,
    pg_create_user,
    pg_delete_project,
    pg_get_project,
    pg_get_user_by_email,
    pg_get_user_by_id,
    pg_list_projects,
    pg_update_project,
)
from app.db.spatial_cache import get_db_path
from app.models.auth_schemas import (
    ProjectCreateRequest,
    ProjectSummary,
    ProjectUpdateRequest,
    UserPublic,
)


def init_auth_project_tables(db_path: Optional[Path] = None) -> None:
    """Create users and projects tables in PostGIS (when active) or SQLite."""
    if db_path is None and is_postgis_enabled():
        init_postgis_pool()
        return

    target_path = db_path or get_db_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(target_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_users_email
            ON users (email)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                city_slug TEXT,
                default_category TEXT,
                target_monthly_rent_inr REAL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_projects_user
            ON projects (user_id, updated_at DESC)
            """
        )
        conn.commit()


def create_user(
    name: str,
    email: str,
    password_hash: str,
    db_path: Optional[Path] = None,
) -> UserPublic:
    """Register a user record, raising ValueError on duplicate email."""
    if db_path is None and is_postgis_enabled():
        return pg_create_user(name=name, email=email, password_hash=password_hash)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)

    user_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    normalized_email = email.strip().lower()

    try:
        with sqlite3.connect(str(target_path)) as conn:
            conn.execute(
                """
                INSERT INTO users (id, name, email, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, name.strip(), normalized_email, password_hash, created_at),
            )
            conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("An account with this email already exists.") from exc

    return UserPublic(
        id=user_id,
        name=name.strip(),
        email=normalized_email,
        created_at=created_at,
    )


def get_user_by_email(
    email: str,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch user row (including password_hash) by normalized email."""
    if db_path is None and is_postgis_enabled():
        return pg_get_user_by_email(email)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)
    normalized_email = email.strip().lower()

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT id, name, email, password_hash, created_at
            FROM users
            WHERE email = ?
            LIMIT 1
            """,
            (normalized_email,),
        ).fetchone()

    if row is None:
        return None

    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "email": str(row["email"]),
        "password_hash": str(row["password_hash"]),
        "created_at": str(row["created_at"]),
    }


def get_user_by_id(
    user_id: str,
    db_path: Optional[Path] = None,
) -> Optional[UserPublic]:
    """Fetch public user profile by user UUID."""
    if db_path is None and is_postgis_enabled():
        return pg_get_user_by_id(user_id)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT id, name, email, created_at
            FROM users
            WHERE id = ?
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()

    if row is None:
        return None

    return UserPublic(
        id=str(row["id"]),
        name=str(row["name"]),
        email=str(row["email"]),
        created_at=str(row["created_at"]),
    )


def _sqlite_row_to_project(row: sqlite3.Row) -> ProjectSummary:
    return ProjectSummary(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        name=str(row["name"]),
        description=str(row["description"] or ""),
        city_slug=row["city_slug"],
        default_category=row["default_category"],
        target_monthly_rent_inr=row["target_monthly_rent_inr"],
        site_count=int(row["site_count"] or 0),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def create_project(
    user_id: str,
    req: ProjectCreateRequest,
    db_path: Optional[Path] = None,
) -> ProjectSummary:
    """Create a saved expansion project scoped strictly to user_id."""
    if db_path is None and is_postgis_enabled():
        return pg_create_project(user_id=user_id, req=req)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)

    project_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    with sqlite3.connect(str(target_path)) as conn:
        conn.execute(
            """
            INSERT INTO projects (
                id, user_id, name, description, city_slug,
                default_category, target_monthly_rent_inr,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                user_id,
                req.name,
                req.description,
                req.city_slug,
                req.default_category,
                req.target_monthly_rent_inr,
                now_iso,
                now_iso,
            ),
        )
        conn.commit()

    return ProjectSummary(
        id=project_id,
        user_id=user_id,
        name=req.name,
        description=req.description,
        city_slug=req.city_slug,
        default_category=req.default_category,
        target_monthly_rent_inr=req.target_monthly_rent_inr,
        site_count=0,
        created_at=now_iso,
        updated_at=now_iso,
    )


def _ensure_saved_sites_exists_sqlite(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'saved_sites'"
    ).fetchone()
    return row is not None


def list_projects(
    user_id: str,
    db_path: Optional[Path] = None,
) -> List[ProjectSummary]:
    """List projects owned by user_id with scoped shortlisted site counts."""
    if db_path is None and is_postgis_enabled():
        return pg_list_projects(user_id)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)

    from app.db.shortlist_store import init_shortlist_table

    init_shortlist_table(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                p.id, p.user_id, p.name, p.description, p.city_slug,
                p.default_category, p.target_monthly_rent_inr,
                p.created_at, p.updated_at,
                COUNT(s.id) AS site_count
            FROM projects p
            LEFT JOIN saved_sites s
              ON s.project_id = p.id AND s.user_id = p.user_id
            WHERE p.user_id = ?
            GROUP BY p.id
            ORDER BY p.updated_at DESC, p.created_at DESC
            """,
            (user_id,),
        ).fetchall()

    return [_sqlite_row_to_project(row) for row in rows]


def get_project(
    project_id: str,
    user_id: str,
    db_path: Optional[Path] = None,
) -> Optional[ProjectSummary]:
    """Fetch a single project owned by user_id, else None."""
    if db_path is None and is_postgis_enabled():
        return pg_get_project(project_id=project_id, user_id=user_id)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)

    from app.db.shortlist_store import init_shortlist_table

    init_shortlist_table(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT
                p.id, p.user_id, p.name, p.description, p.city_slug,
                p.default_category, p.target_monthly_rent_inr,
                p.created_at, p.updated_at,
                COUNT(s.id) AS site_count
            FROM projects p
            LEFT JOIN saved_sites s
              ON s.project_id = p.id AND s.user_id = p.user_id
            WHERE p.id = ? AND p.user_id = ?
            GROUP BY p.id
            LIMIT 1
            """,
            (project_id, user_id),
        ).fetchone()

    return _sqlite_row_to_project(row) if row is not None else None


def update_project(
    project_id: str,
    user_id: str,
    req: ProjectUpdateRequest,
    db_path: Optional[Path] = None,
) -> Optional[ProjectSummary]:
    """Partially update an owned project and return updated summary, else None."""
    if db_path is None and is_postgis_enabled():
        return pg_update_project(project_id=project_id, user_id=user_id, req=req)

    updates: Dict[str, Any] = {}
    for field in (
        "name",
        "description",
        "city_slug",
        "default_category",
        "target_monthly_rent_inr",
    ):
        if field in req.model_fields_set:
            updates[field] = getattr(req, field)

    if not updates:
        return get_project(project_id=project_id, user_id=user_id, db_path=db_path)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)
    now_iso = datetime.now(timezone.utc).isoformat()

    set_clauses = [f"{col} = ?" for col in updates.keys()]
    set_clauses.append("updated_at = ?")
    params = list(updates.values()) + [now_iso, project_id, user_id]

    with sqlite3.connect(str(target_path)) as conn:
        cursor = conn.execute(
            f"""
            UPDATE projects
            SET {", ".join(set_clauses)}
            WHERE id = ? AND user_id = ?
            """,
            tuple(params),
        )
        conn.commit()
        if cursor.rowcount <= 0:
            return None

    return get_project(project_id=project_id, user_id=user_id, db_path=db_path)


def delete_project(
    project_id: str,
    user_id: str,
    db_path: Optional[Path] = None,
) -> bool:
    """Unassign scoped saved sites and delete an owned project."""
    if db_path is None and is_postgis_enabled():
        return pg_delete_project(project_id=project_id, user_id=user_id)

    target_path = db_path or get_db_path()
    init_auth_project_tables(target_path)

    with sqlite3.connect(str(target_path)) as conn:
        if _ensure_saved_sites_exists_sqlite(conn):
            conn.execute(
                """
                UPDATE saved_sites
                SET project_id = NULL
                WHERE project_id = ? AND user_id = ?
                """,
                (project_id, user_id),
            )
        cursor = conn.execute(
            "DELETE FROM projects WHERE id = ? AND user_id = ?",
            (project_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
