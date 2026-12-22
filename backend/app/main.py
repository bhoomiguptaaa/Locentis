from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db.spatial_cache import init_db
from app.routers.spatial import router as spatial_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure SQLite spatial cache tables exist on startup."""
    init_db()
    yield


app = FastAPI(
    title="Locentis Geospatial Intelligence API",
    description=(
        "India-geofenced spatial intelligence backend powered by live "
        "OpenStreetMap Overpass POI ingestion and SQLite spatial caching."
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
