from __future__ import annotations

from typing import Dict, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from app.models.validation_schemas import EvaluateCsvRequest, ValidationReport
from app.services.validation_loader import DEFAULT_OUTLETS_CSV, DEFAULT_VALIDATION_DIR
from app.services.validation_service import run_validation_benchmark

router = APIRouter()

TEMPLATE_CSV_PATH = DEFAULT_VALIDATION_DIR / "outlets_template.csv"

# In-memory cache for the default pilot report, keyed by (mtime, bootstraps, include_rows).
_REPORT_CACHE: Dict[Tuple[float, int, bool], ValidationReport] = {}


def clear_validation_cache() -> None:
    """Clear the cached default validation report (used by tests)."""
    _REPORT_CACHE.clear()


def _get_pilot_report(bootstraps: int, include_rows: bool) -> ValidationReport:
    try:
        mtime = DEFAULT_OUTLETS_CSV.stat().st_mtime
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "validation_dataset_missing",
                "message": "Pilot validation dataset CSV is not available.",
            },
        ) from exc

    cache_key = (mtime, bootstraps, include_rows)
    cached = _REPORT_CACHE.get(cache_key)
    if cached is not None:
        return cached

    try:
        report = run_validation_benchmark(
            csv_path=DEFAULT_OUTLETS_CSV,
            n_bootstraps=bootstraps,
            seed=42,
            include_scored_rows=include_rows,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"error": "invalid_validation_dataset", "message": str(exc)},
        ) from exc

    # Keep only the latest mtime entry per (bootstraps, include_rows) configuration.
    for key in list(_REPORT_CACHE.keys()):
        if key[1] == bootstraps and key[2] == include_rows:
            _REPORT_CACHE.pop(key, None)
    _REPORT_CACHE[cache_key] = report
    return report


@router.get(
    "/api/v1/validation/report",
    response_model=ValidationReport,
    tags=["Validation"],
)
def get_validation_report(
    bootstraps: int = Query(default=500, ge=100, le=2000),
    include_rows: bool = Query(default=False),
) -> ValidationReport:
    """Return the leave-one-out validation benchmark report for the pilot dataset."""
    return _get_pilot_report(bootstraps=bootstraps, include_rows=include_rows)


@router.post(
    "/api/v1/validation/evaluate-csv",
    response_model=ValidationReport,
    tags=["Validation"],
)
def evaluate_validation_csv(payload: EvaluateCsvRequest) -> ValidationReport:
    """Validate an uploaded outlet CSV and run the leave-one-out benchmark on it."""
    try:
        return run_validation_benchmark(
            n_bootstraps=payload.bootstraps,
            seed=payload.seed,
            include_scored_rows=payload.include_rows,
            csv_content=payload.csv_content,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"error": "invalid_validation_csv", "message": str(exc)},
        ) from exc


@router.get(
    "/api/v1/validation/template-csv",
    tags=["Validation"],
)
def get_validation_template_csv() -> FileResponse:
    """Download the field-audit validation CSV template."""
    if not TEMPLATE_CSV_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail={
                "error": "template_missing",
                "message": "Validation CSV template is not available.",
            },
        )
    return FileResponse(
        path=TEMPLATE_CSV_PATH,
        media_type="text/csv",
        filename="locentis_outlets_template.csv",
    )
