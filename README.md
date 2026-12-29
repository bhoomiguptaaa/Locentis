# Locentis — Geospatial Site-Selection & Unit-Economics Intelligence (India)

Locentis is an India-focused commercial location intelligence platform combining live OpenStreetMap Overpass POI ingestion, deterministic spatial viability scoring, INR lease break-even simulation, SQLite site shortlisting, and grounded Gemini investment memos in a single workspace.

---

## Problem Solved

Choosing a physical storefront, cloud kitchen, dark store, or workspace in Indian urban markets typically relies on disconnected broker quotes and intuition rather than verifiable street-level catchment math. Locentis lets operators and expansion teams:

- **Scan any location in India** (`lat: 6.0–37.5`, `lng: 68.0–97.5`) within a `500m–3,000m` walk-in radius or a delivery travel-time isochrone across six business categories (`cafe_fnb`, `cloud_kitchen`, `retail`, `tech_coworking`, `health_wellness`, `quick_commerce`).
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

    Spatial -->|"Pilot hub queries (GIST / ST_DWithin)"| PostGIS[("PostgreSQL + PostGIS / SQLite")]
    Spatial -->|"Fallback outside ingested hubs"| Overpass["OpenStreetMap Overpass API"]
    Spatial <-->|"24h TTL spatial_cache"| PostGIS
    Shortlist <-->|"saved_sites persistence"| PostGIS
    Analyst -->|"Structured JSON / Q&A (rate-limited fallback)"| Gemini["Google Gemini API"]
```

---

## Locentis Viability Index (LVI) Methodology

Every scanned pin receives a deterministic **0–100 Viability Score**, executive grade (`A+` to `D`), and confidence indicator (`high` >= 15 POIs, `medium` >= 6 POIs, `low` < 6 POIs):

1. **Category-Specific LVI Weights & Distance Decay**:
   Each category (`cafe_fnb`, `cloud_kitchen`, `retail`, `tech_coworking`, `health_wellness`, `quick_commerce`) has its own default factor weights, exponential decay rates `exp(-lambda * (distance_m / radius_m))`, anchor multipliers, and `population_demand_share`. Walk-in formats use steep decay (`cafe_fnb`: demand `λ = 2.2`, competition `λ = 2.6`, synergy `λ = 1.8`), while delivery formats use broad decay (`cloud_kitchen`: demand `λ = 0.9`, competition `λ = 1.1`, synergy `λ = 1.0`). Fetch all profiles from `GET /api/v1/spatial/category-profiles`.
2. **Agglomeration Dynamics vs. Cannibalization**:
   Destination clusters can lift demand while hyper-local peers erode it. `cafe_fnb` carries a positive agglomeration bonus inside a `3–14` peer sweet spot (`+12` pts max), while `cloud_kitchen` has `0` walk-in cluster lift (`2–8` peer sweet spot) because delivery competition runs on apps. Direct competitors inside the category cannibalization radius apply a headroom penalty (e.g., `cafe_fnb`: `-10` pts per peer within `200m`, capped at `-30`). Risk flags surface `HYPER_LOCAL_CANNIBALIZATION`, `LOW_ANCHOR_DENSITY`, `SATURATED_CATCHMENT`, and `SPARSE_OSM_DATA`.
3. **Demand Anchor Tier Multipliers**:
   Foot-traffic generators in `demand_anchors` are scaled by category-calibrated draw (e.g., `cafe_fnb` weights malls/metro `1.6x`, while `cloud_kitchen` weights apartments/residential `1.6x / 1.55x` and discounts transit `0.8x`).
4. **Delivery Mode Travel-Time Isochrones**:
   With `service_mode="delivery"`, Locentis resolves a `travel_time_min` GeoJSON polygon via OpenRouteService (`ORS_API_KEY`) or Valhalla (`motor_scooter`), falling back to a deterministic road-calibrated polygon. POIs are filtered against the isochrone and PostGIS queries use `ST_Covers`, while the UI renders the catchment polygon on Mapbox.
5. **WorldPop India Population Density Grid**:
   `worldpop_cells` in PostGIS stores ~1km population grid cells (`backend/scripts/ingest_worldpop.py`, curated Lucknow/Jaipur snapshots in `backend/data/worldpop_snapshots/`). `demand_pull` blends WorldPop residential density with OSM anchor mass using each category's `population_demand_share` (e.g., `cloud_kitchen` `55%`, `cafe_fnb` `20%`).
6. **Tunable Factor Weights & 4-Quadrant Gap Analysis**:
   Slider weights are normalized to `1.0` and recomputed immediately via `POST /api/v1/spatial/rescore` without re-querying Overpass. All POIs are partitioned into `NE`, `NW`, `SE`, `SW` quadrants to compute a `net_opportunity_index` (`0–100`) and recommend the strongest micro-direction.
7. **Explicit Rent Estimates & User-Quoted Rent Override**:
   Commercial rent (`₹/sq.ft/mo`) is always labeled as a `model_estimate` with `min`/`mid`/`max`, `effective_rent_inr_sqft`, and a disclaimer. Pass `user_rent_inr_sqft` to `/api/v1/spatial/analyze` or `/rescore` (or use the inline rent control / slider in the UI) to switch to `source="user_quoted"`, get `delta_vs_estimate_pct` vs. the local benchmark, and keep the real quote synced across Site Score, ROI, AI memos, and shortlist comparisons.

---

## REST API Reference

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health check (`locentis-api`, `storage_backend`, `postgis_enabled`, `ingested_cities`) |
| `GET` | `/api/v1/spatial/coverage` | Pilot city Geofabrik ingestion status, POI counts, and PostGIS readiness |
| `POST` | `/api/v1/spatial/scan` | Query PostGIS-first POIs (ingested pilot hubs) or cache/Overpass (`competitors`, `demand_anchors`, `complementary`) |
| `POST` | `/api/v1/spatial/analyze` | Run POI scan plus LVI score, sub-scores, risk flags, quadrant gaps, and INR rent estimate |
| `POST` | `/api/v1/spatial/rescore` | Recompute LVI score instantaneously from supplied POIs, PostGIS, or cache using updated factor weights and optional `user_rent_inr_sqft` |
| `POST` | `/api/v1/economics/simulate` | Compute monthly lease burden, break-even daily orders, 3 scenarios, rent-to-revenue health, and 12m cash-flow ramp |
| `GET` | `/api/v1/ai/status` | Report whether `GEMINI_API_KEY` is configured and return the active model identifier (unlimited) |
| `POST` | `/api/v1/ai/investment-memo` | Generate structured investment memo grounded in scanned POIs and LVI scores (**rate-limited**) |
| `POST` | `/api/v1/ai/chat` | Interactive analyst Q&A grounded in live POI distances, sub-scores, and rent benchmark (**rate-limited**) |
| `GET` | `/api/v1/shortlist` | List all shortlisted sites persisted in PostGIS or SQLite (`saved_sites`), ordered newest-first |
| `POST` | `/api/v1/shortlist` | Save a candidate site (auto-computes default INR unit economics if omitted) |
| `DELETE` | `/api/v1/shortlist/{site_id}` | Delete a shortlisted site (`404` if not found) |
| `POST` | `/api/v1/shortlist/compare` | Compare `2–3` shortlisted site IDs across LVI, INR ROI, metric winners, and AI verdict (**rate-limited**) |
| `GET` | `/api/v1/validation/report` | Leave-one-out validation benchmark report for the built-in 72-outlet pilot dataset (cached in memory) |
| `POST` | `/api/v1/validation/evaluate-csv` | Run the leave-one-out benchmark on uploaded outlet CSV text (`{"csv_content": "..."}`); returns `422` with a readable error on bad CSV |
| `GET` | `/api/v1/validation/template-csv` | Download the field-audit validation CSV template (`text/csv`) |
| `POST` | `/api/v1/geo/facts` | Compile a scan's deterministic `FactLedger` and retrieve ranked `GeoFact`s + local `DOC-*` policies for `memo` or `chat` |
| `GET` | `/api/v1/geo/documents` | List or filter the 18 curated municipal zoning, rent-norm, and licensing policy digests |
| `GET` | `/api/v1/geo/eval-report` | Return the cached 30-question Geo-Semantic Grounding Eval & synthetic hallucination stress report |
| `POST` | `/api/v1/discovery/search` | Rank Top-K precomputed H3 micro-markets under city, category, INR rent/CapEx budget, and store size filters |
| `GET` | `/api/v1/discovery/hex-grid` | Return GeoJSON `FeatureCollection` of all H3 hexagons for Mapbox choropleth rendering and Top-10 outlines |
| `POST` | `/api/v1/discovery/shortlist-hex` | Directly shortlist any discovered H3 hexagon into `saved_sites` with zero Overpass or Valhalla calls |
| `GET` | `/api/v1/discovery/coverage` | Report H3 precomputation readiness and cell counts across pilot cities (`lucknow`, `jaipur`) |
| `POST` | `/api/v1/auth/register` | Register a new account (PBKDF2-SHA256), initialize a `Default Workspace` project, and issue an HS256 Bearer JWT |
| `POST` | `/api/v1/auth/login` | Authenticate an existing user by email & password and return a Bearer JWT |
| `GET` | `/api/v1/auth/me` | Return the authenticated `UserPublic` profile for the active Bearer token |
| `GET` | `/api/v1/projects` | List all saved expansion projects owned by the authenticated user with scoped `site_count` |
| `POST` | `/api/v1/projects` | Create a new expansion project workspace (`name`, `city_slug`, `default_category`, `target_monthly_rent_inr`) |
| `GET` | `/api/v1/projects/{project_id}` | Fetch one project strictly owned by the authenticated user (`404` across tenants) |
| `PATCH` | `/api/v1/projects/{project_id}` | Update expansion project metadata owned by the authenticated user |
| `DELETE` | `/api/v1/projects/{project_id}` | Delete an owned project cleanly (unassigning its saved sites inside the owner's account) |
| `POST` | `/api/v1/reports/site-pdf` | Generate and stream a ReportLab A4 executive PDF brief for a single scanned site (guest & auth) |
| `POST` | `/api/v1/reports/project-pdf` | Generate and stream a multi-site executive shortlist PDF scoped cleanly by project/tenant |

---

## Geo-Semantic Engine & Grounded Evidence

Locentis eliminates hallucinated spatial figures in both Gemini and deterministic analyst modes using a **retrieve-first, verify-before-render** pipeline:

1. **Deterministic Fact Compiler (`backend/app/services/fact_compiler.py`)**:
   Every `/api/v1/spatial/analyze` or `/rescore` payload compiles cleanly into atomic, ID-tagged `GeoFact`s (`F-SCORE-*`, `F-COUNT-*`, `F-DIST-COMP/ANCHOR/SYNERGY-*`, `F-RENT-EST` vs. `F-RENT-QUOTED`, `F-POP-TOTAL`, `F-CATCHMENT`, `F-QUAD-*`, `F-CLUSTER-STATE`, `F-RISK-*`) with map geometry `EvidenceAnchor`s and authorized numeric tokens.
2. **Curated Municipal Zoning & Licensing Corpus (`backend/data/geo_docs/local_zoning_docs.json`)**:
   18 city-isolated regulatory and lease digests (`DOC-LKO-*` for Lucknow, `DOC-JPR-*` for Jaipur, and `DOC-IND-*` for India-wide FSSAI, Fire NOC, Shops & Establishments, Clinical, Quick-Commerce, and Coworking rules), retrieved via pure-Python spatial proximity (`<= radius_m`) + BM25 lexical ranking (`backend/app/services/geo_retriever.py`).
3. **Strict Claim & Numeric Verifier (`backend/app/services/claim_verifier.py`)**:
   Parses Indian comma numbers (`2,46,678`, `1,15,000`), currency (`₹85`), decimals, percentages (`+66.7%`, `-14%`), and units (`180m`, `1.0 km`) and rejects any claim with empty text, missing citations, unknown `fact_id`s, or unmatched numbers (`grounding_audit.rejected_claims`).
4. **Click-Sentence-to-Map Evidence Highlighting**:
   Verified sentences in the **AI Insights** memo and Analyst Chat carry interactive `fact_id` badges; clicking any sentence highlights its cited POI markers, dashed Target-to-POI connector lines, `90°` quadrant sector wedge polygon, catchment halo, or local zoning authority callout directly on Mapbox.

### 30-Question Grounding Benchmark (`python -m scripts.run_geo_eval`)

Audited across 5 Lucknow and Jaipur pilot scenarios (24 grounded questions across all categories/topics + 6 adversarial cross-city and out-of-scope traps) plus a 10-case synthetic hallucination stress suite:

- **Overall Pass Rate**: `30/30` (`100.0%`)
- **Unsupported Claim Rate**: `0.0%` (`0` escaped ungrounded numbers)
- **Expected Fact Recall**: `100.0%`
- **Adversarial Refusal Pass Rate**: `100.0%` (`6/6`)
- **Synthetic Hallucination Rejection Rate**: `100.0%` (`10/10` fabricated attacks blocked)

Inspect the full benchmark live inside **Validation -> Geo-Semantic Grounding Eval (30 Qs)** or from the terminal:

```bash
cd backend && ../.venv/bin/python -m scripts.run_geo_eval
```

---

## Validation & Backtesting (Leave-One-Out)

Locentis backtests the **Locentis Viability Index (LVI)** against four naive baselines (`Inverse Competitor Count`, `Competitor Count`, `Demand Anchor Count`, and `WorldPop Residential Density`) using paired bootstrap ROC-AUC resampling plus top/bottom-20% slices. Every outlet is scored **without its own POI**.

### 3-Rule Self-Exclusion Leakage Guard

Before any model is scored, each outlet's own POI is removed from every bucket under three deterministic rules:

1. `exact_osm_id` — POI `id` equals the outlet's `osm_id`.
2. `name_and_proximity` — normalized name match (generic tokens stripped) within `75m`.
3. `co_located_same_category` — any competitor POI within `20m` (co-located outlet).

The report exposes a `leakage_audit` block with `zero_leakage_enforced`, `total_outlets_scored`, `outlets_with_self_excluded`, and `exclusions_by_reason`.

### Honest 72-Outlet Pilot Results (`pilot_benchmark_seed`)

All 72 rows in `backend/data/validation/pilot_outlets.csv` (36 Lucknow, 36 Jaipur; 42 operating, 30 closed) carry `audit_tier=pilot_benchmark_seed`. They are a seed/desk benchmark, not field-verified outcomes — treat the numbers as directional.

| Model | ROC-AUC | PR-AUC | Top-20% Survival | Lift vs. Base | Bottom-20% Closure |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Locentis Viability Index | **0.581** | 0.633 | 64.3% | 1.10x | 35.7% |
| Demand Anchor Count | **0.612** | 0.701 | 80.7% | 1.38x | 43.9% |
| Competitor Count | 0.578 | 0.654 | 79.6% | 1.36x | 45.7% |
| WorldPop Residential Density | 0.446 | 0.607 | 61.9% | 1.06x | 40.5% |
| Inverse Competitor Count | 0.422 | 0.546 | 54.3% | 0.93x | 20.4% |

Paired bootstrap verdict (500 resamples): LVI `0.581` vs. best baseline `Demand Anchor Count 0.612` gives `Δ ROC-AUC = -0.031` (95% CI `[-0.124, +0.064]`, `p = 0.476`) — **statistically inconclusive**. All four pairwise comparisons include `0` in their 95% CI.

Slice diagnostics show where LVI helps and where it is weak: `quick_commerce` reaches `ROC-AUC 0.889`, while `cloud_kitchen` is only `0.200` vs. best baseline — narrow slices are directional only.

### Running Validation

```bash
# CLI: full benchmark table, optional JSON/Markdown exports
cd backend && ../.venv/bin/python -m scripts.run_validation --bootstraps 500
cd backend && ../.venv/bin/python -m scripts.run_validation --csv data/validation/pilot_outlets.csv --json-out report.json --markdown-out report.md
```

Upload a `field_verified` CSV by `POST`ing `{"csv_content": "..."}` to `/api/v1/validation/evaluate-csv`, or use the **Validation** button in the navbar to open the scorecard modal, upload a field CSV, download the template (`/api/v1/validation/template-csv`), and reset to the pilot benchmark.

---

## Phase 5: H3 Hexagonal Site Discovery

Locentis eliminates cold-start manual pin-hunting with a deterministic **Discover Top 10** workflow built on Uber H3 spatial indexing (`h3` v4):

1. **Resolution-8 Urban Tessellation (`215` Lucknow / `235` Jaipur Hexes)**:
   `backend/app/services/h3_grid_service.py` tessellates each pilot city's WorldPop residential grid and OSM commercial footprint into resolution-8 hexagons (`~0.74 km²`), assigns unique neighborhood labels (`Hazratganj Core`, `Gomti Nagar • Vibhuti Khand Core`, `C-Scheme Core`, `Mansarovar (E)`), and stores precomputed category scores, INR rent bands, and population telemetry in `h3_hex_scores` (PostGIS `GIST` + SQLite fallback).
2. **Budget-Aware Top-10 Ranking & Explainability**:
   `POST /api/v1/discovery/search` dynamically scales monthly rent by `area_sqft`, classifies every hexagon as `within_budget`, `stretch_budget` (`<= 1.15x`), or `over_budget`, enriches Top-10 areas with INR break-even orders/day and payback estimates (`simulate_unit_economics`), and emits concrete numeric **Reasons** and **Risks**.
3. **Interactive H3 Choropleth & Zero-Pin Shortlisting**:
   Switch the navbar toggle from **Explore Pin** to **Discover Top 10** to render the continuous LVI Mapbox choropleth with `#1`–`#10` centroid badges, inspect any hexagon on hover/click, click **Shortlist Area** to persist candidates into **Shortlist** without dropping a single map pin, or click **Inspect Pin** for full OSM + Geo-Semantic AI deep-dive.

```bash
# Precompute resolution-8 H3 grids across Lucknow and Jaipur (all 6 business categories)
cd backend && .venv/bin/python -m scripts.precompute_h3_grid --city all --resolution 8
```

---

## Phase 6: Authentication, Saved Projects, PDF Reports & Landing Page

1. **Stdlib PBKDF2-SHA256 Auth & HS256 JWT (`backend/app/services/auth_service.py`)**:
   Accounts register/sign in via `/api/v1/auth/*` using `hashlib.pbkdf2_hmac("sha256", ..., 200_000)` + 16-byte salts and standard HS256 JWTs (`JWT_SECRET`, `JWT_EXPIRY_HOURS`).
2. **Owner-Scoped Saved Projects & Strict Tenant Isolation (`backend/app/db/auth_project_store.py`, `backend/app/db/shortlist_store.py`)**:
   Every `projects` CRUD route and authenticated `/api/v1/shortlist`, `/api/v1/shortlist/compare`, and `/api/v1/discovery/shortlist-hex` query isolates rows strictly to `user_id` (while unauthenticated visitors operate strictly on `user_id IS NULL` guest rows). Existing local SQLite databases automatically migrate `user_id` and `project_id` columns on startup.
3. **Server-Side ReportLab Executive PDFs (`backend/app/services/pdf_report_service.py`)**:
   Generates print-ready A4 briefs (`POST /api/v1/reports/site-pdf` and `/api/v1/reports/project-pdf`) with `Rs.` INR formatting, `[Model Estimate]` vs. `[User Quoted]` lease tags, grounded `[F-...]` / `[DOC-...]` memo citations, and a mandatory OpenStreetMap ODbL footer on every page.
4. **No-Signup Interactive Landing Page & ODbL Attribution (`src/components/LandingPage.jsx`, `src/components/MapCanvas.jsx`)**:
   First-time visitors land on quick-launch demo presets (`Lucknow Cloud Kitchen`, `Hazratganj Pin`, `Jaipur C-Scheme`) with zero signup required, alongside persistent `© OpenStreetMap contributors` ODbL links across the landing footer, live map canvas, and PDF reports.

---

## Geofabrik PostGIS Ingestion & AI Rate Limiting

### Pilot City PostGIS Ingestion (`lucknow` & `jaipur`)

When `DATABASE_URL` points to PostgreSQL + PostGIS, `/api/v1/spatial/scan` and `/api/v1/spatial/analyze` query the `GIST`-indexed `osm_pois` table first (`ST_DWithin` + `ST_Distance`) and return `data_source="postgis-geofabrik"` without calling live Overpass inside ingested pilot cities (**Lucknow** and **Jaipur**):

```bash
# 1. Seed deterministic curated JSON snapshots into PostGIS (fast local / CI bootstrap)
cd backend && ../.venv/bin/python -m scripts.ingest_geofabrik --city all --seed-pilot-snapshots

# 2. Download official Geofabrik India .osm.pbf extracts into backend/data/geofabrik/ and ingest
cd backend && ../.venv/bin/python -m scripts.ingest_geofabrik --city all --download

# 3. Stream an existing local .osm.pbf extract clipped to Lucknow or Jaipur
cd backend && ../.venv/bin/python -m scripts.ingest_geofabrik --city lucknow --pbf data/geofabrik/central-zone-latest.osm.pbf
```

### WorldPop Population Density Ingestion (`lucknow` & `jaipur`)

```bash
# Seed curated pilot WorldPop grids into PostGIS (used by CI before pytest)
cd backend && ../.venv/bin/python -m scripts.ingest_worldpop --city all --seed-pilot-snapshots

# Clip a WorldPop India GeoTIFF raster (requires rasterio) into PostGIS
cd backend && ../.venv/bin/python -m scripts.ingest_worldpop --city lucknow --geotiff data/worldpop/ind_ppp_2020_1km.tif
```

### AI Endpoint Rate Limiting

`POST /api/v1/ai/investment-memo`, `POST /api/v1/ai/chat`, and `POST /api/v1/shortlist/compare` enforce an in-memory per-IP sliding-window limit (`X-Forwarded-For` aware), returning `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `X-RateLimit-Reset` on allowed calls and HTTP `429` with `Retry-After` when exceeded. `GET /api/v1/ai/status` and all non-AI routes remain unlimited.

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
| `DATABASE_URL` | Optional | `""` | PostgreSQL + PostGIS DSN (`postgresql://...`) enabling PostGIS `osm_pois`, cache, and shortlist persistence. Leaves SQLite active when blank. |
| `GEMINI_API_KEY` | Optional | `""` | Google Gemini API key enabling live LLM investment memos, chat, and site comparisons. Falls back cleanly to `deterministic-spatial-v1` when blank. |
| `GEMINI_MODEL` | Optional | `gemini-4-hydrogen` | Primary Gemini model (automatically falls back to `gemini-3.5-flash-lite` if unavailable). |
| `AI_RATE_LIMIT_MAX_REQUESTS` | Optional | `12` | Maximum AI/compare requests allowed per IP within `AI_RATE_LIMIT_WINDOW_SECONDS`. |
| `AI_RATE_LIMIT_WINDOW_SECONDS` | Optional | `60` | Sliding-window duration in seconds for AI rate limiting. |
| `LOCENTIS_DB_PATH` | Optional | `backend/locentis.db` | SQLite file path for `spatial_cache` and `saved_sites` when `DATABASE_URL` is unset (`/app/data/locentis.db` in Docker). |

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

Build and start the full stack (`db` PostgreSQL + PostGIS `16-3.4`, `backend` Uvicorn on port `8000`, and `frontend` Nginx on port `5173`):

```bash
# Export optional Mapbox token before building frontend assets
export VITE_MAPBOX_TOKEN=your_mapbox_token_here

# Start full stack
docker compose up --build -d

# Seed Lucknow & Jaipur pilot snapshots into the running PostGIS container
docker compose exec backend python -m scripts.ingest_geofabrik --city all --seed-pilot-snapshots
docker compose exec backend python -m scripts.ingest_worldpop --city all --seed-pilot-snapshots
```

- Frontend UI: `http://localhost:5173`
- Backend Health: `http://localhost:8000/api/health`
- Stop stack (preserving SQLite and PostGIS volumes): `docker compose down`

---

## Testing & Verification

Run the automated backend `pytest` suite, frontend `oxlint` checks, and Vite production build:

```bash
# Backend unit & API tests (set TEST_DATABASE_URL=postgresql://... to include live PostGIS integration & reproducibility tests)
backend/.venv/bin/pytest -v backend/tests

# Frontend lint (zero warnings/errors expected)
npm run lint

# Frontend production bundle
npm run build
```
