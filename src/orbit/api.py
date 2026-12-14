"""ORBIT local API and dashboard server."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from orbit.catalogue import CatalogueError, load_catalogue, refresh_catalogue
from orbit.config import Settings
from orbit.passes import predict_passes

settings = Settings.from_env()
app = FastAPI(
    title="ORBIT Ground Station API",
    description="Receive-first satellite tracking and observation planning platform.",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

WEB_DIR = Path(__file__).parent / "web"
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health() -> dict:
    catalogue = load_catalogue(settings.data_dir)
    return {
        "status": "ok",
        "version": "0.1.0",
        "station_configured": settings.station_configured,
        "catalogue_count": len(catalogue.get("satellites", [])),
        "catalogue_updated_at": catalogue.get("updated_at"),
    }


@app.get("/api/station")
def station() -> dict:
    return {
        "name": settings.station_name or "Unconfigured station",
        "latitude": settings.latitude,
        "longitude": settings.longitude,
        "elevation_m": settings.elevation_m,
        "configured": settings.station_configured,
    }


@app.get("/api/satellites")
def satellites() -> dict:
    return load_catalogue(settings.data_dir)


@app.post("/api/catalogue/refresh")
def catalogue_refresh() -> dict:
    try:
        return refresh_catalogue(settings.data_dir, settings.catalogue_group)
    except CatalogueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/passes")
def passes(
    norad_id: str | None = None,
    hours: float = Query(default=24, gt=0, le=168),
    minimum_elevation: float = Query(default=10, ge=0, le=90),
) -> dict:
    if not settings.station_configured:
        raise HTTPException(
            status_code=409,
            detail="Station coordinates are not configured. Set ORBIT_LATITUDE and ORBIT_LONGITUDE in .env.",
        )
    catalogue = load_catalogue(settings.data_dir)
    records = catalogue.get("satellites", [])
    if norad_id:
        records = [r for r in records if str(r.get("NORAD_CAT_ID")) == norad_id]
    if not records:
        raise HTTPException(status_code=404, detail="No matching satellite records. Refresh the catalogue first.")
    try:
        predictions = predict_passes(
            records,
            settings.latitude,
            settings.longitude,
            settings.elevation_m,
            hours=hours,
            minimum_elevation=minimum_elevation,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"count": len(predictions), "passes": predictions}
