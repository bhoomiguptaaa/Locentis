# Locentis — Geospatial Site-Selection & Unit-Economics Intelligence (India)

Locentis is an India-focused commercial location intelligence platform combining live OpenStreetMap Overpass POI ingestion, deterministic spatial viability scoring, INR lease break-even simulation, SQLite site shortlisting, and grounded Gemini investment memos in a single workspace.

---

## Problem Solved

Choosing a physical storefront, cloud kitchen, dark store, or workspace in Indian urban markets typically relies on disconnected broker quotes and intuition rather than verifiable street-level catchment math. Locentis lets operators and expansion teams:

- **Scan any location in India** (`lat: 6.0–37.5`, `lng: 68.0–97.5`) within a `500m–3,000m` catchment radius across five business categories (`cafe_fnb`, `retail`, `tech_coworking`, `health_wellness`, `quick_commerce`).
- **Audit competitors, demand anchors, and complementary businesses** using real OpenStreetMap POIs rendered as interactive Mapbox GeoJSON layers and density heatmaps.
- **Inspect explainable site scoring** via the Locentis Viability Index (LVI) with real-time weight tuning and 4-quadrant (`NE`, `NW`, `SE`, `SW`) directional gap analysis.
- **Stress-test commercial lease economics in INR** with category baselines, break-even daily orders, Conservative/Base/Optimistic scenarios, and a 12-month cash-flow ramp curve.
- **Compare 2–3 shortlisted sites head-to-head** with persistent SQLite storage, automated metric winners, and grounded AI decision synthesis.

---

## System Architecture

```mermaid
flowchart LR
    UI["React 19 + Mapbox GL JS + Recharts"] -->|"/api/* proxy (Vite / Nginx)"| API["FastAPI Backend (:8000)"]

    subgraph Engines["Domain & Persistence Services"]
        API --> Spatial["Spatial Scanner & LVI Engine"]
        API --> Econ["INR Unit-Economics Simulator"]
        API --> Analyst["AI Analyst Service"]
        API --> Shortlist["Shortlist Manager"]
    end

    Spatial -->|"Live OSM query + mirror failover"| Overpass["OpenStreetMap Overpass API"]
    Spatial <-->|"24h TTL spatial_cache"| SQLite[("SQLite (locentis.db)")]
    Shortlist <-->|"saved_sites persistence"| SQLite
    Analyst -->|"Structured JSON / Q&A (fallback if unconfigured)"| Gemini["Google Gemini API"]
```

---

## Locentis Viability Index (LVI) Methodology

Every scanned pin receives a deterministic **0–100 Viability Score**, executive grade (`A+` to `D`), and confidence indicator (`high` >= 15 POIs, `medium` >= 6 POIs, `low` < 6 POIs):

1. **Exponential Distance-Decay Weighting**:
   Every POI inside `radius_m` is weighted by `exp(-lambda * (distance_m / radius_m))`, giving walkable proximity within `200m–300m` substantially higher weight than edge-of-catchment POIs (`lambda = 2.6` for demand anchors, `3.0` for competitors, `2.4` for complementary venues).
2. **Demand Anchor Tier Multipliers**:
   Foot-traffic generators in `demand_anchors` are scaled by real-world draw:
   - **Tier 1 (`1.6x`)**: Rail/metro stations, subway entrances, malls, universities, department stores, marketplaces.
   - **Tier 2 (`1.3x`)**: Hospitals, colleges, commercial zones, clinics, rail halts.
   - **Tier 3 / Offices (`1.0x`)**: IT/company/coworking/government offices, bus stations, transit platforms (`0.9x` default for other anchors).
3. **Hyper-Local Cannibalization Penalty & Risk Flags**:
   Direct competitors within `200m` of the target pin trigger a `-10` pt penalty per neighbor (capped at `-30` pts) on `competitive_headroom` and raise `HYPER_LOCAL_CANNIBALIZATION`. Additional flags surface `LOW_ANCHOR_DENSITY`, `SATURATED_CATCHMENT`, and `SPARSE_OSM_DATA`.
4. **Tunable Factor Weights**:
   Default sub-score weights are **Demand Pull (`0.35`)**, **Competitive Headroom (`0.30`)**, **Ecosystem Synergy (`0.20`)**, and **Accessibility (`0.15`)**. Adjusted slider weights are normalized to `1.0` and recomputed immediately via `POST /api/v1/spatial/rescore` without re-querying Overpass.
5. **4-Quadrant Directional Gap Analysis & Rent Benchmark**:
   All POIs are partitioned relative to `(lat, lng)` into `NE`, `NW`, `SE`, and `SW` compass quadrants to compute a `net_opportunity_index` (`0–100`) and recommend the strongest micro-direction. Commercial rent benchmarks (`₹/sq.ft/mo`) are modeled from Indian city tiers combined with observed local POI density.

---

## REST API Reference

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health check (`locentis-api`, `region: IN`, version) |
| `POST` | `/api/v1/spatial/scan` | Fetch and bucket OSM POIs (`competitors`, `demand_anchors`, `complementary`) with 24h SQLite caching |
| `POST` | `/api/v1/spatial/analyze` | Run POI scan (cached or live Overpass) plus LVI score, sub-scores, risk flags, quadrant gaps, and INR rent estimate |
| `POST` | `/api/v1/spatial/rescore` | Recompute LVI score instantaneously from supplied POIs or SQLite cache using updated factor weights |
| `POST` | `/api/v1/economics/simulate` | Compute monthly lease burden, break-even daily orders, 3 scenarios, rent-to-revenue health, and 12m cash-flow ramp |
| `GET` | `/api/v1/ai/status` | Report whether `GEMINI_API_KEY` is configured and return the active model identifier |
| `POST` | `/api/v1/ai/investment-memo` | Generate structured investment memo grounded in scanned POIs and LVI scores (with deterministic fallback) |
| `POST` | `/api/v1/ai/chat` | Interactive analyst Q&A grounded in the active pin's live POI distances, sub-scores, and rent benchmark |
| `GET` | `/api/v1/shortlist` | List all shortlisted sites persisted in SQLite (`saved_sites`), ordered newest-first |
| `POST` | `/api/v1/shortlist` | Save a candidate site (auto-computes default INR unit economics if omitted) |
| `DELETE` | `/api/v1/shortlist/{site_id}` | Delete a shortlisted site (`404` if not found) |
| `POST` | `/api/v1/shortlist/compare` | Compare `2–3` shortlisted site IDs across LVI, INR ROI, deterministic metric winners, and AI verdict |

---

## Environment Variables

### Root `.env` (Frontend Build / Dev)

Copy `.env.example` to `.env`:

| Variable | Required | Description |
| :--- | :--- | :--- |
| `VITE_MAPBOX_TOKEN` | Optional | Mapbox GL JS token for interactive vector maps, geojson heatmaps, and India geocoding. Dashboard and API workflows still function with a dark fallback panel if omitted. |
| `VITE_API_BASE_URL` | Optional | Override backend origin in standalone deployments (unneeded in local Vite dev or Docker Nginx proxy, which both proxy `/api/*`). |

### `backend/.env` (Backend Runtime)

Copy `backend/.env.example` to `backend/.env`:

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `GEMINI_API_KEY` | Optional | `""` | Google Gemini API key enabling live LLM investment memos, chat, and site comparisons. Falls back cleanly to `deterministic-spatial-v1` when blank. |
| `GEMINI_MODEL` | Optional | `gemini-4-hydrogen` | Primary Gemini model (automatically falls back to `gemini-3.5-flash-lite` if unavailable). |
| `LOCENTIS_DB_PATH` | Optional | `backend/locentis.db` | SQLite file path for `spatial_cache` and `saved_sites` (`/app/data/locentis.db` in Docker). |

---

## Local Development Setup

### 1. Backend (FastAPI + SQLite)

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
backend/.venv/bin/uvicorn app.main:app --reload --port 8000 --app-dir backend
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

### 2. Frontend (React + Vite)

```bash
npm ci
cp .env.example .env
npm run dev
```

Vite serves the app on `http://localhost:5173` and proxies `/api/*` to `http://127.0.0.1:8000`.

---

## Docker Compose Quickstart

Build and start both containers (`frontend` served by Nginx on port `5173`, `backend` served by Uvicorn on port `8000` with persistent SQLite volume `locentis_data`):

```bash
# Export optional Mapbox token before building frontend assets
export VITE_MAPBOX_TOKEN=your_mapbox_token_here

# Start full stack
docker compose up --build -d
```

- Frontend UI: `http://localhost:5173`
- Backend Health: `http://localhost:8000/api/health`
- Stop stack (preserving SQLite volume): `docker compose down`

---

## Testing & Verification

Run the automated backend `pytest` suite, frontend `oxlint` checks, and Vite production build:

```bash
# Backend unit & API tests (India geofence, Overpass cache, LVI math, INR ROI, AI analyst, shortlist)
backend/.venv/bin/pytest -v backend/tests

# Frontend lint (zero warnings/errors expected)
npm run lint

# Frontend production bundle
npm run build
```
