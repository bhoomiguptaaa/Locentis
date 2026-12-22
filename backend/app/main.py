from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db.shortlist_store import init_shortlist_table
from app.db.spatial_cache import init_db
from app.routers.ai import router as ai_router
from app.routers.economics import router as economics_router
from app.routers.shortlist import router as shortlist_router
from app.routers.spatial import router as spatial_router

# Load backend/.env automatically on startup when present.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure SQLite spatial cache and shortlist tables exist on startup."""
    init_db()
    init_shortlist_table()
    yield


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
