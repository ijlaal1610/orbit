"""ORBIT local API and dashboard server."""

from __future__ import annotations

from pathlib import Path
from datetime import datetime, timezone
import json
import os
import re
import threading

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles


from orbit.catalogue import CatalogueError, load_catalogue, refresh_catalogue, catalogue_is_stale, catalogue_is_fresh
from orbit.autonomy import (AutonomyError, evaluate_opportunities, load_equipment_profile, load_signal_catalogue, save_equipment_profile, save_signal_catalogue, schedule_opportunities, run_autonomy_cycle, load_autonomy_status, load_operator_signal_catalogue, refresh_satnogs_signals, satnogs_catalogue_is_stale, load_receiver_profile, save_receiver_profile)
from orbit.config import Settings
from orbit.observations import (
    create_observation,
    create_observations_from_passes,
    export_observations,
    get_observation_intelligence,
    MountSafetyError,
    MountSimulator,
    initialise_database,
    list_observations,
    link_observation_asset,
    list_all_observation_assets,
    list_observation_assets,
    unlink_observation_asset,
    update_observation,
)
from orbit.passes import predict_passes, satellite_positions
from orbit.tracking import SatelliteTracker
from orbit.controller import AutonomousMissionController
from orbit.receiver import ReceiverAutomation
from orbit.sdr import CaptureManager, SDRException, discover_devices
from orbit.satdump import SatDumpException, SatDumpManager, get_satdump_profile, list_satdump_profiles
from orbit.satdump_products import list_products, resolve_image_product

settings = Settings.from_env()
mount_simulator = MountSimulator.from_env()
satellite_tracker = SatelliteTracker(mount_simulator)
app = FastAPI(
    title="ORBIT Ground Station API",
    description="Receive-first satellite tracking and observation planning platform.",
    version="0.4.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

WEB_DIR = Path(__file__).parent / "web"
sdr_manager = CaptureManager(settings.data_dir)
satdump_manager = SatDumpManager(settings.data_dir)
receiver_automation = ReceiverAutomation(settings.data_dir, sdr_manager, satdump_manager)
autonomous_controller = AutonomousMissionController(satellite_tracker, settings.data_dir, receiver_automation)
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


_autonomy_shutdown = threading.Event()
_autonomy_thread: threading.Thread | None = None
_tracking_thread: threading.Thread | None = None


def _autonomy_worker() -> None:
    try:
        interval = max(60, min(3600, int(os.getenv("ORBIT_AUTONOMY_INTERVAL_SECONDS", "900"))))
    except ValueError:
        interval = 900
    while not _autonomy_shutdown.is_set():
        try:
            try:
                refresh_hours = max(1, min(168, int(os.getenv("ORBIT_CATALOGUE_REFRESH_HOURS", "6"))))
            except ValueError:
                refresh_hours = 6
            if catalogue_is_stale(settings.data_dir, refresh_after_seconds=refresh_hours * 3600):
                try:
                    refresh_catalogue(settings.data_dir, settings.catalogue_group)
                except CatalogueError:
                    pass
            if satnogs_catalogue_is_stale(settings.data_dir):
                try:
                    refresh_satnogs_signals(settings.data_dir)
                except AutonomyError:
                    pass
            catalogue = load_catalogue(settings.data_dir)
            if not catalogue_is_fresh(settings.data_dir):
                status = {"state": "blocked", "message": "Orbital catalogue is missing or older than 24 hours; autonomous scheduling is paused.",
                          "last_run_at": datetime.now(timezone.utc).isoformat()}
                settings.data_dir.mkdir(parents=True, exist_ok=True)
                (settings.data_dir / "autonomy_status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
            elif settings.station_configured:
                run_autonomy_cycle(settings.data_dir, settings.latitude, settings.longitude,
                    settings.elevation_m, catalogue.get("satellites", []))
            else:
                status = {"state": "blocked", "message": "Configure station coordinates before autonomous scheduling.",
                          "last_run_at": datetime.now(timezone.utc).isoformat()}
                settings.data_dir.mkdir(parents=True, exist_ok=True)
                (settings.data_dir / "autonomy_status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
        except Exception as exc:
            status = {"state": "error", "message": str(exc)[:1000],
                      "last_run_at": datetime.now(timezone.utc).isoformat()}
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            (settings.data_dir / "autonomy_status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
        _autonomy_shutdown.wait(interval)




def _tracking_worker() -> None:
    while not _autonomy_shutdown.is_set():
        try:
            catalogue = load_catalogue(settings.data_dir)
            autonomous_controller.tick(settings.latitude, settings.longitude,
                settings.elevation_m, catalogue.get("satellites", []))
        except Exception:
            pass
        _autonomy_shutdown.wait(1.0)


@app.on_event("startup")
def startup() -> None:
    global _autonomy_thread
    initialise_database(settings.data_dir)
    _autonomy_shutdown.clear()
    if _autonomy_thread is None or not _autonomy_thread.is_alive():
        _autonomy_thread = threading.Thread(target=_autonomy_worker, name="orbit-autonomy", daemon=True)
        _autonomy_thread.start()
    global _tracking_thread
    if _tracking_thread is None or not _tracking_thread.is_alive():
        _tracking_thread = threading.Thread(target=_tracking_worker, name="orbit-tracking", daemon=True)
        _tracking_thread.start()


@app.on_event("shutdown")
def shutdown() -> None:
    receiver_state = receiver_automation.status().get("state")
    if receiver_state in {"queued", "capturing"}:
        receiver_automation.stop("ORBIT server is shutting down.")
    _autonomy_shutdown.set()
    if _autonomy_thread and _autonomy_thread.is_alive():
        _autonomy_thread.join(timeout=2)
    if _tracking_thread and _tracking_thread.is_alive():
        _tracking_thread.join(timeout=2)


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health() -> dict:
    catalogue = load_catalogue(settings.data_dir)
    return {
        "status": "ok",
        "version": "0.4.0",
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
def satellites(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=500, ge=1, le=2000),
) -> dict:
    catalogue = load_catalogue(settings.data_dir)
    records = catalogue.get("satellites", [])
    if q:
        needle = q.casefold().strip()
        records = [
            record for record in records
            if needle in str(record.get("OBJECT_NAME", "")).casefold()
            or needle in str(record.get("NORAD_CAT_ID", "")).casefold()
            or needle in str(record.get("OBJECT_ID", "")).casefold()
        ]
    return {**catalogue, "count": len(records), "satellites": records[:limit]}


@app.get("/api/positions")
def positions(limit: int = Query(default=150, ge=1, le=500)) -> dict:
    """Return current sub-satellite points for the cached catalogue."""
    catalogue = load_catalogue(settings.data_dir)
    records = catalogue.get("satellites", [])[:limit]
    if not records:
        raise HTTPException(status_code=404, detail="No satellite records. Refresh the catalogue first.")
    try:
        current = satellite_positions(records)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "count": len(current),
        "timestamp": current[0]["timestamp"] if current else None,
        "positions": current,
        "catalogue_updated_at": catalogue.get("updated_at"),
    }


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


@app.get("/api/observations")
def observations(
    status: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict:
    try:
        records = list_observations(settings.data_dir, status=status, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"count": len(records), "observations": records}


@app.get("/api/observations/intelligence")
def observations_intelligence(limit: int = Query(default=100, ge=1, le=500)) -> dict:
    """Return mission counts, the next planned session, and a derived-state timeline."""
    try:
        return get_observation_intelligence(settings.data_dir, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/observations/from-passes", status_code=201)
def observations_schedule_passes(payload: dict) -> dict:
    """Schedule only the pass predictions explicitly selected by the operator."""
    selected_passes = payload.get("passes")
    try:
        result = create_observations_from_passes(settings.data_dir, selected_passes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        **result,
        "created_count": len(result["created"]),
        "duplicate_count": len(result["duplicates"]),
    }


@app.post("/api/observations", status_code=201)
def observations_create(payload: dict) -> dict:
    try:
        record = create_observation(settings.data_dir, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"observation": record}


@app.patch("/api/observations/{observation_id}")
def observations_update(observation_id: int, payload: dict) -> dict:
    try:
        record = update_observation(settings.data_dir, observation_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return {"observation": record}



@app.get("/api/observation-assets")
def observation_assets() -> dict:
    """List all capture and SatDump assets linked to observation sessions."""
    records = list_all_observation_assets(settings.data_dir)
    return {"count": len(records), "assets": records}


@app.get("/api/observations/{observation_id}/assets")
def observation_assets_for_session(observation_id: int) -> dict:
    records = list_observation_assets(settings.data_dir, observation_id)
    if records is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return {"count": len(records), "assets": records}


@app.post("/api/observations/{observation_id}/assets", status_code=201)
def observation_asset_link(observation_id: int, payload: dict) -> dict:
    asset_type = str(payload.get("asset_type", "")).strip()
    asset_id = str(payload.get("asset_id", "")).strip()
    relative_path = payload.get("relative_path")
    if not re.fullmatch(r"[a-f0-9]{12}", asset_id):
        raise HTTPException(status_code=422, detail="asset_id must be a 12-character hexadecimal identifier")
    try:
        source_capture_id = None
        if asset_type == "capture":
            capture = sdr_manager.get(asset_id)
            if capture.get("status") not in {"completed", "stopped"}:
                raise HTTPException(status_code=409, detail="Only finished captures can be linked")
        elif asset_type in {"satdump_job", "product"}:
            job = satdump_manager.get(asset_id)
            if job.get("status") not in {"completed", "failed"}:
                raise HTTPException(status_code=409, detail="Only finished SatDump jobs can be linked")
            if asset_type == "product":
                products = list_products(satdump_manager.job_dir, asset_id)
                if not isinstance(relative_path, str) or not any(
                    item["relative_path"] == relative_path for item in products
                ):
                    raise HTTPException(status_code=404, detail="SatDump product not found")
            source_capture_id = str(job.get("capture_id", ""))
            if not re.fullmatch(r"[a-f0-9]{12}", source_capture_id):
                raise HTTPException(status_code=409, detail="SatDump job has no valid source capture reference")
            source_capture = sdr_manager.get(source_capture_id)
            if source_capture.get("status") not in {"completed", "stopped"}:
                raise HTTPException(status_code=409, detail="Source capture is not finished")
        else:
            raise ValueError("asset_type must be capture, satdump_job, or product")
        record = link_observation_asset(
            settings.data_dir, observation_id, asset_type, asset_id, relative_path
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Capture or SatDump job not found") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="SatDump output directory not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    if asset_type in {"satdump_job", "product"}:
        # Preserve the full provenance chain: decoded output -> SatDump job -> source capture.
        if asset_type == "product":
            link_observation_asset(settings.data_dir, observation_id, "satdump_job", asset_id)
        link_observation_asset(settings.data_dir, observation_id, "capture", source_capture_id)
    return {"asset": record}


@app.delete("/api/observations/{observation_id}/assets/{asset_link_id}")
def observation_asset_unlink(observation_id: int, asset_link_id: int) -> dict:
    if not unlink_observation_asset(settings.data_dir, observation_id, asset_link_id):
        raise HTTPException(status_code=404, detail="Observation asset link not found")
    return {"deleted": True, "asset_link_id": asset_link_id}

@app.get("/api/observations/export")
def observations_export(format: str = Query(default="csv", pattern="^(csv|json)$")) -> Response:
    content, media_type = export_observations(settings.data_dir, format)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="orbit-observations.{format}"'},
    )


@app.get("/api/sdr/devices")
def sdr_devices() -> dict:
    """Discover supported receive-only SDR devices and installed tools."""
    return discover_devices()


@app.get("/api/sdr/captures")
def sdr_captures() -> dict:
    records = sdr_manager.list()
    return {"count": len(records), "captures": records}


@app.post("/api/sdr/captures", status_code=202)
def sdr_capture_start(payload: dict) -> dict:
    try:
        return {"capture": sdr_manager.start(payload)}
    except SDRException as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/sdr/captures/{capture_id}")
def sdr_capture_status(capture_id: str) -> dict:
    try:
        return {"capture": sdr_manager.get(capture_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Capture not found") from exc


@app.post("/api/sdr/captures/{capture_id}/stop")
def sdr_capture_stop(capture_id: str) -> dict:
    try:
        return {"capture": sdr_manager.stop(capture_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Capture not found") from exc


@app.get("/api/sdr/captures/{capture_id}/download")
def sdr_capture_download(capture_id: str) -> FileResponse:
    try:
        path = sdr_manager.file_path(capture_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Capture not found") from exc
    except SDRException as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@app.get("/api/sdr/captures/{capture_id}/spectrum")
def sdr_capture_spectrum(capture_id: str) -> dict:
    try:
        return sdr_manager.spectrum(capture_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Capture not found") from exc
    except SDRException as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/satdump")
def satdump_status() -> dict:
    """Report optional SatDump installation and offline-processing capability."""
    return satdump_manager.discover()


@app.get("/api/satdump/jobs")
def satdump_jobs() -> dict:
    jobs = satdump_manager.list()
    return {"count": len(jobs), "jobs": jobs}


@app.post("/api/satdump/jobs", status_code=202)
def satdump_job_start(payload: dict) -> dict:
    try:
        profile_id = str(payload.get("profile_id", "")).strip() or None
        pipeline_id = str(payload.get("pipeline_id", "")).strip()
        if profile_id:
            profile = get_satdump_profile(profile_id)
            pipeline_id = profile["pipeline_id"]
        job = satdump_manager.start(
            sdr_manager,
            str(payload.get("capture_id", "")),
            pipeline_id,
            profile_id=profile_id,
            parameters=payload.get("parameters"),
        )
        return {"job": job}
    except SatDumpException as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/satdump/jobs/{job_id}")
def satdump_job_status(job_id: str) -> dict:
    try:
        return {"job": satdump_manager.get(job_id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="SatDump job not found") from exc


@app.get("/api/satdump/profiles")
def satdump_profiles() -> dict:
    profiles = list_satdump_profiles()
    return {"count": len(profiles), "profiles": profiles}


@app.get("/api/satdump/jobs/{job_id}/products")
def satdump_job_products(job_id: str) -> dict:
    """List supported image and metadata products generated by one SatDump job."""
    try:
        job = satdump_manager.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="SatDump job not found") from exc
    if job.get("status") not in {"completed", "failed"}:
        raise HTTPException(status_code=409, detail="SatDump job has not finished")
    try:
        products = list_products(satdump_manager.job_dir, job_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="SatDump output directory not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"job_id": job_id, "capture_id": job.get("capture_id"), "count": len(products), "products": products}


@app.get("/api/satdump/jobs/{job_id}/products/{relative_path:path}")
def satdump_job_product_image(job_id: str, relative_path: str) -> FileResponse:
    """Serve a supported image product from inside a SatDump job directory only."""
    try:
        job = satdump_manager.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="SatDump job not found") from exc
    if job.get("status") not in {"completed", "failed"}:
        raise HTTPException(status_code=409, detail="SatDump job has not finished")
    try:
        path, media_type = resolve_image_product(satdump_manager.job_dir, job_id, relative_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Product not found") from exc
    return FileResponse(path, media_type=media_type, filename=path.name)



@app.get("/api/autonomy/status")
def autonomy_status() -> dict:
    """Return the latest unattended scheduler cycle summary."""
    return {**load_autonomy_status(settings.data_dir),
            "tracking": autonomous_controller.status(),
            "receiver": receiver_automation.status()}


@app.get("/api/autonomy/profile")
def autonomy_profile() -> dict:
    """Return the configured receive-only equipment profile."""
    return load_equipment_profile(settings.data_dir)


@app.put("/api/autonomy/profile")
def autonomy_profile_update(payload: dict) -> dict:
    try:
        return save_equipment_profile(settings.data_dir, payload)
    except AutonomyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/autonomy/receiver")
def autonomy_receiver_profile() -> dict:
    return load_receiver_profile(settings.data_dir)


@app.put("/api/autonomy/receiver")
def autonomy_receiver_profile_update(payload: dict) -> dict:
    try:
        return save_receiver_profile(settings.data_dir, payload)
    except AutonomyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/autonomy/signals")
def autonomy_signals() -> dict:
    """Return operator-curated satellite receive-signal metadata."""
    return load_operator_signal_catalogue(settings.data_dir)


@app.put("/api/autonomy/signals")
def autonomy_signals_update(payload: dict) -> dict:
    try:
        return save_signal_catalogue(settings.data_dir, payload)
    except AutonomyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/autonomy/signals/refresh")
def autonomy_signals_refresh() -> dict:
    try:
        return refresh_satnogs_signals(settings.data_dir)
    except AutonomyError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/autonomy/evaluate")
def autonomy_evaluate(hours: float = Query(default=48, gt=0, le=168)) -> dict:
    """Rank upcoming passes that match explicit station and signal capabilities."""
    if not settings.station_configured:
        raise HTTPException(status_code=409, detail="Configure station coordinates before autonomous planning.")
    profile = load_equipment_profile(settings.data_dir)
    catalogue = load_catalogue(settings.data_dir)
    try:
        return evaluate_opportunities(catalogue.get("satellites", []),
            settings.latitude, settings.longitude, settings.elevation_m, profile,
            load_signal_catalogue(settings.data_dir), hours=hours)
    except (AutonomyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/autonomy/schedule")
def autonomy_schedule() -> dict:
    """Schedule compatible opportunities only when the operator has enabled autonomy."""
    profile = load_equipment_profile(settings.data_dir)
    if not profile.get("enabled"):
        raise HTTPException(status_code=409, detail="Autonomous scheduling is disabled in the equipment profile.")
    evaluation = autonomy_evaluate(hours=48)
    if not evaluation.get("candidates"):
        return {"created": [], "duplicates": [], "created_count": 0,
                "duplicate_count": 0, "blocked_reason": evaluation.get("blocked_reason")}
    try:
        result = schedule_opportunities(settings.data_dir, evaluation, profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**result, "created_count": len(result["created"]),
            "duplicate_count": len(result["duplicates"]),
            "eligible_count": evaluation["eligible_count"]}


@app.post("/api/mount/track")
def mount_track(payload: dict) -> dict:
    autonomous_controller.set_manual_override()
    if not settings.station_configured:
        raise HTTPException(status_code=409, detail="Configure station coordinates before satellite tracking.")
    norad_id = str(payload.get("norad_id", "")).strip()
    if not norad_id.isdigit():
        raise HTTPException(status_code=422, detail="norad_id must be a numeric catalogue ID")
    catalogue = load_catalogue(settings.data_dir)
    record = next((item for item in catalogue.get("satellites", []) if str(item.get("NORAD_CAT_ID")) == norad_id), None)
    if record is None:
        raise HTTPException(status_code=404, detail="Satellite not found in cached catalogue. Refresh it first.")
    try:
        return satellite_tracker.start(record, settings.latitude, settings.longitude, settings.elevation_m)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/mount/tracking")
def mount_tracking_status() -> dict:
    try:
        return satellite_tracker.update(settings.latitude, settings.longitude, settings.elevation_m)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/mount/tracking/stop")
def mount_tracking_stop() -> dict:
    autonomous_controller.set_manual_override()
    return satellite_tracker.stop()


@app.get("/api/mount/status")
def mount_status() -> dict:
    return mount_simulator.status()


@app.post("/api/mount/move")
def mount_move(payload: dict) -> dict:
    autonomous_controller.set_manual_override()
    try:
        return mount_simulator.move(payload.get("azimuth_deg"), payload.get("elevation_deg"))
    except MountSafetyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/mount/stop")
def mount_stop() -> dict:
    autonomous_controller.set_manual_override()
    return mount_simulator.stop()


@app.post("/api/mount/emergency-stop")
def mount_emergency_stop() -> dict:
    autonomous_controller.set_manual_override()
    return mount_simulator.stop(emergency=True)


@app.post("/api/mount/reset")
def mount_reset() -> dict:
    return mount_simulator.reset_emergency_stop()
