"""Compatibility-aware autonomous mission planning for ORBIT.

This module plans receive-only opportunities. It never assumes that orbital
catalogue records contain radio frequencies; signal metadata must be curated
separately and station hardware capabilities must be configured explicitly.
"""
from __future__ import annotations

import json
import math
import re
import requests
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orbit.passes import predict_passes
from orbit.tracking import satellite_pointing


class AutonomyError(ValueError):
    """Invalid equipment, signal metadata, or mission-planning configuration."""


def _read_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AutonomyError(f"Unable to read {path.name}: {exc}") from exc
    if not isinstance(value, dict):
        raise AutonomyError(f"{path.name} must contain a JSON object")
    return value


def load_equipment_profile(data_dir: Path) -> dict[str, Any]:
    return _read_json(data_dir / "equipment_profile.json", {
        "configured": False, "enabled": False, "antenna_bands_hz": [],
        "receiver_bands_hz": [], "modulations": [], "polarizations": [],
        "minimum_elevation_deg": 10, "maximum_missions_per_run": 20,
        "profile_name": "Unconfigured receive station",
    })


def save_equipment_profile(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise AutonomyError("Profile must be a JSON object")
    bands = {}
    for field in ("antenna_bands_hz", "receiver_bands_hz"):
        values = payload.get(field, [])
        if not isinstance(values, list) or len(values) > 32:
            raise AutonomyError(f"{field} must be a list of at most 32 frequency bands")
        clean = []
        for band in values:
            if not isinstance(band, dict):
                raise AutonomyError(f"Each {field} entry must be an object")
            low, high = band.get("min"), band.get("max")
            if (isinstance(low, bool) or isinstance(high, bool)
                    or not isinstance(low, (int, float)) or not isinstance(high, (int, float))
                    or not math.isfinite(low) or not math.isfinite(high)
                    or low <= 0 or high < low):
                raise AutonomyError(f"{field} entries require positive min and max Hz, with max >= min")
            clean.append({"min": float(low), "max": float(high)})
        bands[field] = clean
    for field in ("modulations", "polarizations"):
        values = payload.get(field, [])
        if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() or len(v) > 40 for v in values):
            raise AutonomyError(f"{field} must be a list of non-empty strings")
    minimum = payload.get("minimum_elevation_deg", 10)
    maximum = payload.get("maximum_missions_per_run", 20)
    if isinstance(minimum, bool) or not isinstance(minimum, (int, float)) or not 0 <= minimum <= 90:
        raise AutonomyError("minimum_elevation_deg must be between 0 and 90")
    if isinstance(maximum, bool) or not isinstance(maximum, int) or not 1 <= maximum <= 100:
        raise AutonomyError("maximum_missions_per_run must be between 1 and 100")
    enabled = payload.get("enabled", False)
    if not isinstance(enabled, bool):
        raise AutonomyError("enabled must be a boolean")
    result = {
        "configured": bool(bands["antenna_bands_hz"] and bands["receiver_bands_hz"] and payload.get("modulations") and payload.get("polarizations")),
        "enabled": enabled,
        "profile_name": str(payload.get("profile_name", "Receive station"))[:100],
        **bands,
        "modulations": sorted({v.strip().upper() for v in payload.get("modulations", [])}),
        "polarizations": sorted({v.strip().upper() for v in payload.get("polarizations", [])}),
        "minimum_elevation_deg": float(minimum),
        "maximum_missions_per_run": maximum,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "receive_only",
    }
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "equipment_profile.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, indent=2), encoding="utf-8")
    temporary.replace(target)
    return result


def load_operator_signal_catalogue(data_dir: Path) -> dict[str, Any]:
    return _read_json(data_dir / "signal_catalogue.json", {"source": "operator-curated", "satellites": {}})


def load_signal_catalogue(data_dir: Path) -> dict[str, Any]:
    """Merge operator entries and active community downlink records."""
    operator = load_operator_signal_catalogue(data_dir)
    community = _read_json(data_dir / "satnogs_signal_catalogue.json", {"satellites": {}})
    merged: dict[str, list[dict]] = {}
    for source in (operator, community):
        for norad, entries in source.get("satellites", {}).items():
            target = merged.setdefault(str(norad), [])
            seen = {(x.get("frequency_hz"), x.get("modulation"), x.get("polarization")) for x in target}
            for entry in entries:
                key = (entry.get("frequency_hz"), entry.get("modulation"), entry.get("polarization"))
                if key not in seen:
                    target.append(entry)
                    seen.add(key)
    return {"source": "SatNOGS DB community data + operator-curated overrides",
            "satellites": merged,
            "satnogs_updated_at": community.get("updated_at"),
            "operator_updated_at": operator.get("updated_at")}


def load_satnogs_signal_catalogue(data_dir: Path) -> dict[str, Any]:
    return _read_json(data_dir / "satnogs_signal_catalogue.json", {"source": "SatNOGS DB", "satellites": {}})


def satnogs_catalogue_is_stale(data_dir: Path, refresh_after_seconds: int = 86400,
                               now: datetime | None = None) -> bool:
    payload = load_satnogs_signal_catalogue(data_dir)
    updated = payload.get("updated_at")
    if not updated:
        return True
    try:
        stamp = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return True
        age = ((now or datetime.now(timezone.utc)) - stamp.astimezone(timezone.utc)).total_seconds()
        return age >= refresh_after_seconds
    except (TypeError, ValueError):
        return True


def refresh_satnogs_signals(data_dir: Path) -> dict[str, Any]:
    """Fetch public active downlink records from SatNOGS DB (CC BY-SA 4.0)."""
    base = "https://db.satnogs.org/api/"
    headers = {"User-Agent": "ORBIT-Ground-Station/0.5 (+receive-only)"}

    def fetch_all(endpoint: str, params: dict) -> list[dict]:
        url = base + endpoint
        results: list[dict] = []
        for page in range(50):
            response = requests.get(url, params=params if page == 0 else None,
                                    timeout=30, headers=headers)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, list):
                results.extend(item for item in payload if isinstance(item, dict))
                break
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise AutonomyError(f"Unexpected SatNOGS {endpoint} response format")
            results.extend(item for item in payload["results"] if isinstance(item, dict))
            next_url = payload.get("next")
            if not next_url:
                break
            if not str(next_url).startswith(base):
                raise AutonomyError("SatNOGS pagination returned an unexpected host")
            url, params = str(next_url), None
        else:
            raise AutonomyError(f"SatNOGS {endpoint} exceeded the 50-page safety limit")
        return results

    try:
        satellites = fetch_all("satellites/", {"format": "json"})
        transmitters = fetch_all("transmitters/", {"format": "json", "alive": "true"})
    except (requests.RequestException, ValueError) as exc:
        raise AutonomyError(f"SatNOGS signal catalogue request failed: {exc}") from exc

    satellite_ids = {}
    for satellite in satellites:
        norad = satellite.get("norad_cat_id")
        sat_id = satellite.get("sat_id") or satellite.get("id")
        if norad is not None and sat_id is not None:
            satellite_ids[str(sat_id)] = str(norad)

    grouped: dict[str, list[dict]] = {}
    refreshed = datetime.now(timezone.utc).isoformat()
    for transmitter in transmitters:
        if transmitter.get("alive") is False or str(transmitter.get("unconfirmed", "false")).lower() == "true":
            continue
        low, high = transmitter.get("downlink_low"), transmitter.get("downlink_high")
        try:
            low = float(low) if low is not None else None
            high = float(high) if high is not None else low
        except (TypeError, ValueError):
            continue
        if low is None or high is None or not math.isfinite(low) or not math.isfinite(high) or low <= 0 or high < low:
            continue
        satellite = transmitter.get("satellite")
        if isinstance(satellite, dict):
            norad = satellite.get("norad_cat_id")
            sat_key = satellite.get("sat_id") or satellite.get("id")
            norad = str(norad) if norad is not None else satellite_ids.get(str(sat_key))
        else:
            norad = transmitter.get("norad_cat_id") or satellite_ids.get(str(satellite))
        if not norad or not str(norad).isdigit():
            continue
        mode = transmitter.get("mode")
        if isinstance(mode, dict):
            mode = mode.get("name") or mode.get("mode")
        modulation = str(mode or "").strip().upper()
        if not modulation:
            continue
        description = str(transmitter.get("description") or "")
        polarization_match = re.search(r"\b(RHCP|LHCP|RH|LH|HORIZONTAL|VERTICAL|LINEAR)\b", description.upper())
        polarization = polarization_match.group(1) if polarization_match else "UNSPECIFIED"
        polarization = {"RH": "RHCP", "LH": "LHCP"}.get(polarization, polarization)
        frequency = (low + high) / 2.0
        uuid = str(transmitter.get("uuid") or "unknown")
        grouped.setdefault(str(norad), []).append({
            "frequency_hz": frequency, "modulation": modulation,
            "polarization": polarization, "protocol": description[:80],
            "source": f"SatNOGS DB transmitter {uuid} (CC BY-SA 4.0)",
            "verified_at": refreshed,
        })
    if not grouped:
        raise AutonomyError("SatNOGS returned no usable active downlink records; previous cache was preserved")
    payload = {"source": "SatNOGS DB API", "license": "CC BY-SA 4.0",
        "attribution": "Libre Space Foundation / SatNOGS DB",
        "updated_at": refreshed, "satellites": grouped}
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "satnogs_signal_catalogue.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    temporary.replace(target)
    return {"updated_at": refreshed, "satellite_count": len(grouped),
        "transmitter_count": sum(len(items) for items in grouped.values()),
        "source": payload["source"], "license": payload["license"]}


def save_signal_catalogue(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    satellites = payload.get("satellites") if isinstance(payload, dict) else None
    if not isinstance(satellites, dict) or len(satellites) > 5000:
        raise AutonomyError("satellites must be an object keyed by NORAD catalogue ID")
    clean: dict[str, list[dict[str, Any]]] = {}
    for norad, signals in satellites.items():
        if not str(norad).isdigit() or not isinstance(signals, list) or len(signals) > 20:
            raise AutonomyError("Each satellite key must be a numeric NORAD ID with a list of signals")
        clean_signals = []
        for signal in signals:
            if not isinstance(signal, dict):
                raise AutonomyError("Signal entries must be objects")
            frequency = signal.get("frequency_hz")
            modulation = str(signal.get("modulation", "")).strip().upper()
            polarization = str(signal.get("polarization", "")).strip().upper()
            if (isinstance(frequency, bool) or not isinstance(frequency, (int, float))
                    or not math.isfinite(frequency) or frequency <= 0):
                raise AutonomyError("Each signal requires a positive frequency_hz")
            if not modulation or len(modulation) > 40:
                raise AutonomyError("Each signal requires a modulation label")
            if len(polarization) > 40:
                raise AutonomyError("Polarization must be at most 40 characters")
            source = str(signal.get("source", "")).strip()
            if not source:
                raise AutonomyError("Each signal requires a verification source")
            clean_signals.append({
                "frequency_hz": float(frequency), "modulation": modulation,
                "polarization": polarization or "UNSPECIFIED",
                "protocol": str(signal.get("protocol", ""))[:80],
                "source": source[:200],
                "verified_at": str(signal.get("verified_at", ""))[:80],
            })
        clean[str(norad)] = clean_signals
    result = {"source": "operator-curated; verify regulatory and technical details",
              "updated_at": datetime.now(timezone.utc).isoformat(), "satellites": clean}
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "signal_catalogue.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, indent=2), encoding="utf-8")
    temporary.replace(target)
    return result


def _in_band(frequency: float, bands: list[dict]) -> bool:
    return any(band["min"] <= frequency <= band["max"] for band in bands)


def compatible_signals_for_satellite(norad_id: str, profile: dict, signal_catalogue: dict) -> list[dict]:
    """Return only signals matching every configured receive capability."""
    matches = []
    for signal in signal_catalogue.get("satellites", {}).get(str(norad_id), []):
        frequency = float(signal["frequency_hz"])
        if not _in_band(frequency, profile.get("antenna_bands_hz", [])):
            continue
        if not _in_band(frequency, profile.get("receiver_bands_hz", [])):
            continue
        if signal.get("modulation") not in profile.get("modulations", []):
            continue
        if ("ANY" not in profile.get("polarizations", [])
                and signal.get("polarization", "UNSPECIFIED") not in profile.get("polarizations", [])):
            continue
        matches.append(signal)
    return matches


def evaluate_opportunities(records: list[dict], latitude: float, longitude: float,
                           elevation_m: float, profile: dict, signals: dict,
                           hours: float = 48, now: datetime | None = None) -> dict:
    """Predict passes and retain only explicitly compatible receive opportunities."""
    if not profile.get("configured"):
        return {"generated_at": (now or datetime.now(timezone.utc)).isoformat(),
                "eligible_count": 0, "rejected_count": 0, "candidates": [],
                "blocked_reason": "Configure antenna and receiver frequency bands first."}
    if not records:
        return {"generated_at": (now or datetime.now(timezone.utc)).isoformat(),
                "eligible_count": 0, "rejected_count": 0, "candidates": [],
                "blocked_reason": "Refresh the satellite catalogue first."}
    predictions = predict_passes(records, latitude, longitude, elevation_m,
        start=now, hours=hours, minimum_elevation=float(profile.get("minimum_elevation_deg", 10)))
    by_id = {str(r.get("NORAD_CAT_ID")): r for r in records}
    signal_map = signals.get("satellites", {})
    candidates, rejected = [], 0
    for item in predictions:
        norad = str(item["norad_id"])
        record = by_id.get(norad, {})
        advertised = signal_map.get(norad, [])
        compatible = []
        reasons = []
        for signal in advertised:
            frequency = float(signal["frequency_hz"])
            if not _in_band(frequency, profile.get("antenna_bands_hz", [])):
                reasons.append("outside antenna band"); continue
            if not _in_band(frequency, profile.get("receiver_bands_hz", [])):
                reasons.append("outside receiver band"); continue
            if signal["modulation"] not in profile.get("modulations", []):
                reasons.append("unsupported modulation"); continue
            if ("ANY" not in profile.get("polarizations", [])
                    and signal.get("polarization", "UNSPECIFIED") not in profile.get("polarizations", [])):
                reasons.append("unsupported polarization"); continue
            compatible.append(signal)
        if not compatible:
            rejected += 1
            continue
        rise = datetime.fromisoformat(item["rise"].replace("Z", "+00:00"))
        setting = datetime.fromisoformat(item["set"].replace("Z", "+00:00"))
        culmination = datetime.fromisoformat(item["culmination"].replace("Z", "+00:00"))
        duration = max(0, (setting-rise).total_seconds())
        peak_pointing = satellite_pointing(record, latitude, longitude, elevation_m, culmination)
        score = round(max(0.0, peak_pointing["elevation_deg"]) * 10 + min(duration / 60, 30), 2)
        candidates.append({**item, "satellite_name": record.get("OBJECT_NAME", item.get("name", "Unknown")),
            "compatible_signals": compatible, "duration_seconds": round(duration),
            "maximum_elevation_deg": peak_pointing["elevation_deg"],
            "score": score,
            "compatibility": "verified against configured bands and curated signal metadata"})
    candidates.sort(key=lambda c: (-c["score"], c["rise"]))
    return {"generated_at": (now or datetime.now(timezone.utc)).isoformat(),
            "eligible_count": len(candidates), "rejected_count": rejected,
            "candidates": candidates,
            "blocked_reason": None if candidates else "No predicted pass has verified compatible signal metadata."}


def schedule_opportunities(data_dir: Path, evaluation: dict, profile: dict) -> dict:
    from orbit.observations import create_observations_from_passes, list_observations

    def normalise(value: str) -> str:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()

    existing = list_observations(data_dir, limit=1000)
    existing_keys = {
        (str(item.get("satellite_norad_id") or ""),
         normalise(item["scheduled_start"]), normalise(item["scheduled_end"]))
        for item in existing
    }
    fresh, duplicates = [], []
    for candidate in evaluation.get("candidates", []):
        key = (str(candidate["norad_id"]), normalise(candidate["rise"]), normalise(candidate["set"]))
        if key in existing_keys:
            duplicates.append(candidate)
        else:
            fresh.append(candidate)
    selected = fresh[:int(profile.get("maximum_missions_per_run", 20))]
    passes = [{
        "name": candidate["satellite_name"], "norad_id": candidate["norad_id"],
        "rise": candidate["rise"], "culmination": candidate["culmination"],
        "set": candidate["set"], "orbital_epoch": candidate.get("orbital_epoch"),
        "minimum_elevation_deg": candidate.get("minimum_elevation_deg", 10),
        "data_source": candidate.get("data_source", "CelesTrak GP/OMM"),
    } for candidate in selected]
    result = create_observations_from_passes(data_dir, passes) if passes else {"created": [], "duplicates": []}
    result["duplicates"] = duplicates + result["duplicates"]
    return result



def run_autonomy_cycle(data_dir: Path, latitude: float, longitude: float,
                       elevation_m: float, records: list[dict],
                       now: datetime | None = None) -> dict:
    """Run one opt-in unattended planning cycle and persist its audit summary."""
    profile = load_equipment_profile(data_dir)
    if not profile.get("enabled"):
        result = {"state": "disabled", "created_count": 0, "duplicate_count": 0,
                  "eligible_count": 0, "message": "Autonomous scheduling is disabled."}
    elif not profile.get("configured"):
        result = {"state": "blocked", "created_count": 0, "duplicate_count": 0,
                  "eligible_count": 0, "message": "Configure antenna and receiver capabilities first."}
    else:
        evaluation = evaluate_opportunities(records, latitude, longitude, elevation_m,
            profile, load_signal_catalogue(data_dir), hours=48, now=now)
        scheduled = schedule_opportunities(data_dir, evaluation, profile) if evaluation.get("candidates") else {"created": [], "duplicates": []}
        result = {
            "state": "active", "created_count": len(scheduled["created"]),
            "duplicate_count": len(scheduled["duplicates"]),
            "eligible_count": evaluation["eligible_count"],
            "rejected_count": evaluation["rejected_count"],
            "message": evaluation.get("blocked_reason") or "Autonomous planning cycle completed.",
            "generated_at": evaluation["generated_at"],
        }
    result["last_run_at"] = datetime.now(timezone.utc).isoformat()
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "autonomy_status.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, indent=2), encoding="utf-8")
    temporary.replace(target)
    return result


def load_autonomy_status(data_dir: Path) -> dict[str, Any]:
    return _read_json(data_dir / "autonomy_status.json", {
        "state": "not_started", "created_count": 0, "duplicate_count": 0,
        "eligible_count": 0, "message": "The background scheduler has not completed a cycle yet.",
    })



def load_receiver_profile(data_dir: Path) -> dict[str, Any]:
    return _read_json(data_dir / "receiver_profile.json", {
        "configured": False, "enabled": False, "backend": "rtl_sdr",
        "sample_rate": 250000, "gain_db": None,
        "frequency_correction_ppm": 0, "maximum_duration_seconds": 480,
        "receive_only": True,
    })


def save_receiver_profile(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise AutonomyError("Receiver profile must be a JSON object")
    backend = str(payload.get("backend", "rtl_sdr"))
    if backend != "rtl_sdr":
        raise AutonomyError("Autonomous capture currently supports only the real RTL-SDR backend")
    sample_rate = payload.get("sample_rate", 250000)
    if isinstance(sample_rate, bool) or sample_rate not in {250000, 1024000, 2048000}:
        raise AutonomyError("sample_rate must be 250000, 1024000, or 2048000 samples/second")
    duration = payload.get("maximum_duration_seconds", 480)
    if isinstance(duration, bool) or not isinstance(duration, int) or not 10 <= duration <= 900:
        raise AutonomyError("maximum_duration_seconds must be an integer between 10 and 900")
    gain = payload.get("gain_db")
    if gain is not None:
        if isinstance(gain, bool) or not isinstance(gain, (int, float)) or not math.isfinite(gain) or not 0 <= gain <= 50:
            raise AutonomyError("gain_db must be between 0 and 50, or null for automatic gain")
        gain = float(gain)
    ppm = payload.get("frequency_correction_ppm", 0)
    if isinstance(ppm, bool) or not isinstance(ppm, int) or not -100 <= ppm <= 100:
        raise AutonomyError("frequency_correction_ppm must be an integer between -100 and 100")
    enabled = payload.get("enabled", False)
    if not isinstance(enabled, bool):
        raise AutonomyError("enabled must be a boolean")
    result = {
        "configured": True, "enabled": enabled, "backend": backend,
        "sample_rate": int(sample_rate), "gain_db": gain,
        "frequency_correction_ppm": ppm,
        "maximum_duration_seconds": duration, "receive_only": True,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "receiver_profile.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, indent=2), encoding="utf-8")
    temporary.replace(target)
    return result
