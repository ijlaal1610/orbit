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
from orbit.segment_runner import SegmentCaptureCoordinator, SegmentExecutionError
from orbit.segment_store import SegmentLedger, SegmentLedgerError
from orbit.decoder_worker import SatDumpQueueWorker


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
        self._segment_ledger = SegmentLedger(self.data_dir)
        self._segment_ledger.recover_after_restart()
        self._segment_runner: SegmentCaptureCoordinator | None = None
        self._decoder_worker = SatDumpQueueWorker(
            self.data_dir, self.capture_manager, self.satdump_manager, self._segment_ledger
        )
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
            equipment = load_equipment_profile(self.data_dir)

            if not profile.get("enabled") or not profile.get("configured"):
                was_active = bool(self._segment_runner and self._segment_runner.observation_id is not None)
                if was_active:
                    self._segment_runner.stop("receiver_disabled")
                self._status = {
                    "state": "stopped" if was_active else "disabled",
                    "message": "Automatic SDR capture was stopped because the receiver is disabled." if was_active
                               else "Automatic SDR capture is disabled or not configured.",
                    "hardware_connected": False,
                    "decoder_worker": self._decoder_worker.status(),
                }
                self._save_status()
                return dict(self._status)
            if not equipment.get("configured"):
                if self._segment_runner and self._segment_runner.observation_id is not None:
                    self._segment_runner.stop("equipment_profile_unconfigured")
                self._status = {"state": "blocked", "hardware_connected": False,
                    "message": "Antenna and receiver compatibility profile must be configured before automatic capture."}
                self._save_status()
                return dict(self._status)

            observation_id = int(mission["id"])
            if self._last_completed_observation_id == observation_id:
                decode = self._decoder_worker.tick()
                self._status.update({"decoder_worker": decode})
                try:
                    manifest = self._segment_ledger.get(observation_id)
                    self._status["segments"] = manifest["segments"]
                    self._status["decoder_queue"] = manifest["decoder_queue"]
                except (KeyError, SegmentLedgerError):
                    pass
                if decode.get("state") == "processing":
                    self._status["state"] = "decoding"
                elif decode.get("state") == "completed":
                    self._status["state"] = "decoded"
                    self._status["message"] = "All captured segments have completed decoding."
                elif decode.get("state") == "failed":
                    self._status["state"] = "decode_failed"
                    self._status["message"] = decode.get("message", "Segment decoding failed.")
                self._save_status()
                return dict(self._status)

            if self._segment_runner and self._segment_runner.observation_id not in {None, observation_id}:
                self._segment_runner.stop("mission_changed")
                self._segment_runner = None

            devices = self._scan_devices()
            rtl_devices = [device for device in devices.get("devices", [])
                           if device.get("backend") == "rtl_sdr"]
            if self._segment_runner is None or self._segment_runner.observation_id is None:
                if not devices.get("tools", {}).get("rtl_sdr") or not rtl_devices:
                    self._status = {
                        "state": "hardware_unavailable", "hardware_connected": False,
                        "message": "Automatic capture requires rtl_sdr, rtl_test, and a detected RTL-SDR receiver. No simulated capture will be substituted.",
                        "device_warnings": devices.get("warnings", []),
                    }
                    self._save_status()
                    return dict(self._status)
                try:
                    decoder_profile, decoder_parameters = resolve_decoder_profile(
                        satellite_name, str(mission.get("satellite_norad_id") or ""), signal
                    )
                    pass_start = datetime.fromisoformat(
                        str(mission["scheduled_start"]).replace("Z", "+00:00")
                    )
                    self._segment_runner = SegmentCaptureCoordinator(
                        self.data_dir, self.capture_manager, self._segment_ledger
                    )
                    segment_state = self._segment_runner.start(
                        mission, signal, satellite_name, pass_start, pass_end,
                        profile, equipment, now=current, record=record, station=station,
                        decoder_profile_id=decoder_profile,
                        decoder_parameters=decoder_parameters,
                    )
                    self._observation_id = observation_id
                except (KeyError, TypeError, ValueError, SDRException, SegmentExecutionError,
                        SegmentLedgerError) as exc:
                    self._segment_runner = None
                    self._status = {"state": "error", "hardware_connected": bool(rtl_devices),
                                    "message": f"Segmented capture could not start: {exc}"}
                    self._save_status()
                    return dict(self._status)
            else:
                try:
                    segment_state = self._segment_runner.tick(current)
                except (KeyError, TypeError, ValueError, SDRException, SegmentExecutionError,
                        SegmentLedgerError) as exc:
                    segment_state = self._segment_runner.status(
                        f"Segment execution requires operator review: {exc}"
                    )

            decode_state = self._decoder_worker.tick()
            if segment_state.get("state") in {"complete", "stopped"}:
                self._last_completed_observation_id = observation_id
            worker_state = decode_state.get("state")
            if worker_state == "processing":
                state = "decoding"
            elif worker_state == "completed":
                state = "decoded"
            elif worker_state == "failed":
                state = "decode_failed"
            elif segment_state.get("state") == "capturing":
                state = "capturing"
            elif segment_state.get("state") == "complete":
                state = "capture_complete" if worker_state == "idle" else worker_state
            elif segment_state.get("state") == "stopped":
                state = "stopped"
            else:
                state = segment_state.get("state", "segment_ready")

            self._status = {
                "state": state,
                "hardware_connected": bool(rtl_devices),
                "observation_id": observation_id,
                "segments": segment_state.get("segments", []),
                "segment_index": segment_state.get("segment_index"),
                "segment_count": segment_state.get("segment_count", 0),
                "decoder_queue": segment_state.get("decoder_queue", []),
                "decoder_worker": decode_state,
                "capture_state": segment_state.get("state"),
                "message": segment_state.get("message", "Autonomous segmented receiver is active."),
            }
            segment_index = segment_state.get("segment_index")
            segments = segment_state.get("segments", [])
            if isinstance(segment_index, int) and 0 <= segment_index < len(segments):
                active_segment = segments[segment_index]
                for field in ("nominal_frequency_hz", "corrected_frequency_hz",
                              "doppler_offset_hz", "range_rate_km_s", "duration_seconds"):
                    if field in active_segment:
                        self._status[field] = active_segment[field]
                self._status["sample_rate"] = int(profile["sample_rate"])
            if decode_state.get("state") in {"failed", "interrupted"}:
                self._status["decoder_message"] = decode_state.get("message")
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
            if self._segment_runner and self._segment_runner.observation_id is not None:
                segment_state = self._segment_runner.stop(reason)
                self._last_completed_observation_id = self._segment_runner.observation_id
                self._status.update({
                    "state": "stopped",
                    "capture_state": segment_state.get("state"),
                    "segments": segment_state.get("segments", []),
                    "segment_index": segment_state.get("segment_index"),
                    "segment_count": segment_state.get("segment_count", 0),
                    "decoder_queue": segment_state.get("decoder_queue", []),
                    "message": reason,
                })
                self._save_status()
                return dict(self._status)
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

    def process_decoder_queue(self) -> dict[str, Any]:
        """Advance one queued decode even when no satellite pass is active."""
        with self._lock:
            result = self._decoder_worker.tick()
            self._status["decoder_worker"] = result
            observation_id = self._status.get("observation_id")
            if isinstance(observation_id, int):
                try:
                    manifest = self._segment_ledger.get(observation_id)
                    self._status["segments"] = manifest["segments"]
                    self._status["decoder_queue"] = manifest["decoder_queue"]
                except (KeyError, SegmentLedgerError):
                    pass
            self._save_status()
            return result

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._status)
