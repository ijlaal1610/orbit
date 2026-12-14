"""Autonomous receive-only capture and SatDump orchestration.

Real capture is opt-in and requires a detected RTL-SDR device. Synthetic captures
are never started by this controller and are never submitted to SatDump.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orbit.autonomy import load_receiver_profile, load_equipment_profile, _in_band
from orbit.tracking import doppler_corrected_frequency_hz
from orbit.observations import link_observation_asset
from orbit.sdr import MAX_CAPTURE_BYTES, SDRException, discover_devices
from orbit.satdump import SatDumpException
from orbit.satdump_products import list_products


NOAA_NORAD_TO_NUMBER = {
    "25338": "15",
    "28654": "18",
    "33591": "19",
}


def resolve_decoder_profile(satellite_name: str, norad_id: str,
                            signal: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """Choose only an explicitly supported decoder from signal metadata."""
    modulation = str(signal.get("modulation", "")).strip().upper().replace("_", " ")
    protocol = str(signal.get("protocol", "")).strip().upper()
    name = satellite_name.upper()
    if modulation == "APT" or "APT" in protocol:
        parameters: dict[str, Any] = {}
        satellite_number = NOAA_NORAD_TO_NUMBER.get(str(norad_id))
        if satellite_number:
            parameters["satellite_number"] = satellite_number
        return "noaa_apt", parameters
    if "LRPT" in modulation or "LRPT" in protocol:
        if "M2-X" in name and "80K" in modulation + " " + protocol:
            return "meteor_m2x_lrpt_80k", {}
        if "M2-X" in name:
            return "meteor_m2x_lrpt", {}
        return "meteor_m2_lrpt", {}
    return None, {}


class ReceiverAutomation:
    """Owns one unattended capture/decode pipeline at a time."""

    def __init__(self, data_dir: Path, capture_manager: Any, satdump_manager: Any):
        self.data_dir = data_dir
        self.capture_manager = capture_manager
        self.satdump_manager = satdump_manager
        self._lock = threading.RLock()
        self._last_device_scan = 0.0
        self._device_scan: dict[str, Any] | None = None
        self._observation_id: int | None = None
        self._capture_id: str | None = None
        self._satdump_job_id: str | None = None
        self._decoder_profile_id: str | None = None
        self._decoder_parameters: dict[str, Any] = {}
        self._capture_truncated = False
        self._last_completed_observation_id: int | None = None
        self._status: dict[str, Any] = self._load_status()
        previous_id = self._status.get("observation_id")
        self._last_completed_observation_id = int(previous_id) if isinstance(previous_id, int) else None

    def _load_status(self) -> dict[str, Any]:
        path = self.data_dir / "autonomous_receiver_status.json"
        try:
            status = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"state": "idle", "message": "No autonomous receiver activity yet.",
                    "hardware_connected": False}
        if status.get("state") in {"capturing", "queued", "decoding"}:
            return {"state": "interrupted", "message": "The server restarted during a receiver job; inspect capture history before resuming.",
                    "hardware_connected": False, "previous_capture_id": status.get("capture_id"),
                    "observation_id": status.get("observation_id")}
        return status

    def _save_status(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        path = self.data_dir / "autonomous_receiver_status.json"
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(self._status, indent=2), encoding="utf-8")
        temporary.replace(path)

    def _scan_devices(self) -> dict[str, Any]:
        if self._device_scan is None or time.monotonic() - self._last_device_scan >= 30:
            self._device_scan = discover_devices()
            self._last_device_scan = time.monotonic()
        return self._device_scan

    def tick(self, mission: dict[str, Any], signal: dict[str, Any],
             satellite_name: str, pass_end: datetime,
             now: datetime | None = None, record: dict[str, Any] | None = None,
             station: tuple[float, float, float] | None = None) -> dict[str, Any]:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._lock:
            profile = load_receiver_profile(self.data_dir)
            if not profile.get("enabled") or not profile.get("configured"):
                if self._capture_id:
                    return self.stop("Automatic receiver capture was disabled while a capture was running.")
                if self._satdump_job_id:
                    return self._poll_satdump_job()
                self._status = {"state": "disabled", "message": "Automatic SDR capture is disabled or not configured.",
                                "hardware_connected": False}
                self._save_status()
                return dict(self._status)

            equipment = load_equipment_profile(self.data_dir)
            if not equipment.get("configured"):
                self._status = {"state": "blocked", "hardware_connected": False,
                                "message": "Antenna and receiver compatibility profile must be configured before automatic capture."}
                self._save_status()
                return dict(self._status)
            observation_id = int(mission["id"])
            if self._last_completed_observation_id == observation_id:
                return dict(self._status)
            if self._observation_id is not None and self._observation_id != observation_id:
                if self._capture_id:
                    self.stop("Mission changed while a receiver job was active.")
                    return dict(self._status)
                if self._satdump_job_id:
                    previous = self._poll_satdump_job()
                    if previous.get("state") == "decoding":
                        return previous
                self._reset_pipeline()

            if self._capture_id:
                return self._poll_capture(mission, profile)

            if self._satdump_job_id:
                status = self._poll_satdump_job()
                if status.get("state") == "decoding":
                    return status
                self._reset_pipeline()
                return status

            devices = self._scan_devices()
            rtl_devices = [device for device in devices.get("devices", [])
                           if device.get("backend") == "rtl_sdr"]
            if not devices.get("tools", {}).get("rtl_sdr") or not rtl_devices:
                self._status = {
                    "state": "hardware_unavailable", "hardware_connected": False,
                    "message": "Automatic capture requires rtl_sdr, rtl_test, and a detected RTL-SDR receiver. No simulated capture will be substituted.",
                    "device_warnings": devices.get("warnings", []),
                }
                self._save_status()
                return dict(self._status)

            try:
                nominal_frequency = float(signal["frequency_hz"])
                doppler = {"nominal_frequency_hz": nominal_frequency,
                           "corrected_frequency_hz": nominal_frequency,
                           "doppler_offset_hz": 0.0, "range_rate_km_s": 0.0}
                if record is not None and station is not None:
                    doppler = doppler_corrected_frequency_hz(
                        record, nominal_frequency, station[0], station[1], station[2], current
                    )
                frequency = int(round(doppler["corrected_frequency_hz"]))
                equipment = load_equipment_profile(self.data_dir)
                if not _in_band(frequency, equipment.get("antenna_bands_hz", [])):
                    raise SDRException("Doppler-corrected frequency falls outside the configured antenna band")
                if not _in_band(frequency, equipment.get("receiver_bands_hz", [])):
                    raise SDRException("Doppler-corrected frequency falls outside the configured receiver band")
                sample_rate = int(profile["sample_rate"])
                remaining = max(0, int((pass_end - current).total_seconds()))
                size_limited_duration = MAX_CAPTURE_BYTES // (sample_rate * 2)
                duration = min(remaining, int(profile["maximum_duration_seconds"]),
                               int(size_limited_duration), 900)
                if duration < 10:
                    self._status = {"state": "window_too_short", "hardware_connected": True,
                        "message": "Less than ten seconds remain in this pass; automatic capture was not started."}
                    self._save_status()
                    return dict(self._status)
                decoder_profile, decoder_parameters = resolve_decoder_profile(
                    satellite_name, str(mission.get("satellite_norad_id") or ""), signal
                )
                capture = self.capture_manager.start({
                    "backend": "rtl_sdr", "frequency_hz": frequency,
                    "sample_rate": sample_rate, "duration_seconds": duration,
                    "gain_db": profile.get("gain_db"),
                    "frequency_correction_ppm": profile.get("frequency_correction_ppm", 0),
                })
                self._observation_id = observation_id
                self._capture_id = capture["id"]
                self._decoder_profile_id = decoder_profile
                self._decoder_parameters = decoder_parameters
                self._capture_truncated = duration < remaining
                self._status = {
                    "state": "capturing", "hardware_connected": True,
                    "observation_id": observation_id, "capture_id": capture["id"],
                    "frequency_hz": frequency, "nominal_frequency_hz": nominal_frequency,
                    "doppler_offset_hz": round(doppler["doppler_offset_hz"], 2),
                    "range_rate_km_s": round(doppler["range_rate_km_s"], 6),
                    "sample_rate": sample_rate,
                    "duration_seconds": duration, "truncated": self._capture_truncated,
                    "decoder_profile": decoder_profile,
                    "message": "Real RTL-SDR capture started for the scheduled satellite pass.",
                }
            except (KeyError, TypeError, ValueError, SDRException) as exc:
                self._status = {"state": "error", "hardware_connected": bool(rtl_devices),
                                "message": f"Automatic capture could not start: {exc}"}
            self._save_status()
            return dict(self._status)

    def _poll_capture(self, mission: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
        try:
            capture = self.capture_manager.get(self._capture_id)
        except (KeyError, TypeError) as exc:
            self._status = {"state": "error", "hardware_connected": False,
                            "message": f"Capture job disappeared: {exc}"}
            self._save_status()
            return dict(self._status)
        if capture.get("status") in {"queued", "capturing"}:
            self._status.update({"state": capture["status"], "capture": capture,
                                 "message": "RTL-SDR is recording the scheduled pass."})
        elif capture.get("status") == "completed":
            try:
                link_observation_asset(self.data_dir, int(mission["id"]), "capture", self._capture_id)
            except (ValueError, KeyError):
                pass
            if self._decoder_profile_id:
                if self._decoder_profile_id == "noaa_apt" and "start_timestamp" not in self._decoder_parameters:
                    try:
                        started = datetime.fromisoformat(capture["started_at"].replace("Z", "+00:00"))
                        self._decoder_parameters["start_timestamp"] = int(started.timestamp())
                    except (KeyError, TypeError, ValueError):
                        pass
                try:
                    job = self.satdump_manager.start(
                        self.capture_manager, self._capture_id,
                        self._decoder_profile_id, profile_id=self._decoder_profile_id,
                        parameters=self._decoder_parameters,
                    )
                    self._satdump_job_id = job["id"]
                    try:
                        link_observation_asset(self.data_dir, int(mission["id"]), "satdump_job", job["id"])
                    except (ValueError, KeyError):
                        pass
                    self._status.update({"state": "decoding", "satdump_job_id": job["id"],
                        "message": "Capture complete; SatDump is processing the real RF recording."})
                except SatDumpException as exc:
                    self._status.update({"state": "capture_complete_decoder_unavailable",
                        "message": f"Capture saved, but automatic decoding could not start: {exc}"})
                    self._last_completed_observation_id = int(mission["id"])
            else:
                self._status.update({"state": "capture_complete_no_decoder",
                    "message": "Capture saved. No supported automatic decoder profile matches this signal."})
                self._last_completed_observation_id = int(mission["id"])
            self._status["capture"] = capture
            self._capture_id = None
        elif capture.get("status") in {"failed", "stopped"}:
            self._status.update({"state": capture["status"], "capture": capture,
                "message": capture.get("error") or "Capture ended before normal completion."})
            self._last_completed_observation_id = int(mission["id"])
            self._capture_id = None
        self._save_status()
        return dict(self._status)

    def _poll_satdump_job(self) -> dict[str, Any]:
        try:
            job = self.satdump_manager.get(self._satdump_job_id)
        except (KeyError, TypeError) as exc:
            self._status.update({"state": "error", "message": f"SatDump job disappeared: {exc}"})
            self._save_status()
            return dict(self._status)
        if job.get("status") in {"queued", "processing"}:
            self._status.update({"state": "decoding", "satdump_job": job,
                                 "message": "SatDump is processing the recorded downlink."})
        else:
            self._status.update({"state": "decoded" if job.get("status") == "completed" else "decode_failed",
                                 "satdump_job": job,
                                 "message": "SatDump processing completed." if job.get("status") == "completed" else job.get("error", "SatDump processing failed.")})
            self._last_completed_observation_id = self._observation_id
            if job.get("status") == "completed":
                try:
                    for product in list_products(self.satdump_manager.job_dir, self._satdump_job_id):
                        link_observation_asset(self.data_dir, int(self._observation_id),
                            "product", self._satdump_job_id, product["relative_path"])
                except (ValueError, KeyError, OSError):
                    pass
        self._save_status()
        return dict(self._status)

    def stop(self, reason: str = "Automatic receiver capture stopped by operator.") -> dict[str, Any]:
        with self._lock:
            if self._capture_id:
                try:
                    self.capture_manager.stop(self._capture_id)
                except KeyError:
                    pass
            self._status.update({"state": "stopped", "message": reason})
            if self._observation_id is not None:
                self._last_completed_observation_id = self._observation_id
            if self._capture_id:
                try:
                    deadline = time.monotonic() + 2.0
                    capture = self.capture_manager.get(self._capture_id)
                    while capture.get("status") in {"queued", "capturing"} and time.monotonic() < deadline:
                        time.sleep(0.05)
                        capture = self.capture_manager.get(self._capture_id)
                    if capture.get("status") in {"stopped", "completed"} and self._observation_id is not None:
                        link_observation_asset(self.data_dir, self._observation_id, "capture", self._capture_id)
                except (KeyError, ValueError, TypeError):
                    pass
            self._capture_id = None
            self._save_status()
            return dict(self._status)

    def _reset_pipeline(self) -> None:
        self._observation_id = None
        self._capture_id = None
        self._satdump_job_id = None
        self._decoder_profile_id = None
        self._decoder_parameters = {}
        self._capture_truncated = False

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._status)
