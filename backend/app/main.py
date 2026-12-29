from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db.auth_project_store import init_auth_project_tables
from app.db.h3_store import init_h3_table
from app.db.postgis_store import (
    close_postgis_pool,
    init_postgis_pool,
    is_postgis_enabled,
)
from app.db.shortlist_store import init_shortlist_table
from app.db.spatial_cache import init_db
from app.routers.ai import router as ai_router
from app.routers.auth import router as auth_router
from app.routers.discovery import router as discovery_router
from app.routers.economics import router as economics_router
from app.routers.geo_semantic import router as geo_semantic_router
from app.routers.projects import router as projects_router
from app.routers.reports import router as reports_router
from app.routers.shortlist import router as shortlist_router
from app.routers.spatial import router as spatial_router
from app.routers.validation import router as validation_router

# Load backend/.env automatically on startup when present.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize PostGIS or SQLite tables on startup and cleanly close pools."""
    if is_postgis_enabled():
        init_postgis_pool()
    else:
        init_db()
        init_shortlist_table()
        init_h3_table()
        init_auth_project_tables()
    try:
        yield
    finally:
        close_postgis_pool()


app = FastAPI(
    title="Locentis Geospatial Intelligence API",
    description=(
        "India-geofenced spatial intelligence and AI site-selection backend "
        "powered by live OpenStreetMap Overpass POI ingestion, SQLite spatial "
        "caching, and Gemini."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(spatial_router)
app.include_router(ai_router)
app.include_router(economics_router)
app.include_router(shortlist_router)
app.include_router(validation_router)
app.include_router(geo_semantic_router)
app.include_router(discovery_router)
app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(reports_router)
