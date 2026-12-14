"""Sequential execution of a durable receive-only pass segment plan.

This coordinator owns capture sequencing only. Decoder jobs are durably queued;
a separate worker is responsible for SatDump execution. It never substitutes
synthetic I/Q for a real receiver and never resumes in-flight hardware after a
process restart.
"""
from __future__ import annotations

from datetime import datetime, timezone
import time
from pathlib import Path
from typing import Any

from orbit.autonomy import _in_band
from orbit.observations import link_observation_asset
from orbit.sdr import MAX_CAPTURE_BYTES, SDRException
from orbit.segment_store import SegmentLedger, SegmentLedgerError
from orbit.segments import plan_capture_segments
from orbit.tracking import doppler_corrected_frequency_hz


class SegmentExecutionError(ValueError):
    """A pass cannot safely be started or advanced."""


def _utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise SegmentExecutionError("Execution timestamp must be valid ISO-8601") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise SegmentExecutionError("All execution timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


class SegmentCaptureCoordinator:
    """Run one pass as sequential, bounded RTL-SDR captures."""

    def __init__(self, data_dir: Path, capture_manager: Any, ledger: SegmentLedger | None = None):
        self.data_dir = Path(data_dir)
        self.capture_manager = capture_manager
        self.ledger = ledger or SegmentLedger(self.data_dir)
        self.observation_id: int | None = None
        self.capture_id: str | None = None
        self.segment_index: int | None = None
        self._record: dict[str, Any] | None = None
        self._station: tuple[float, float, float] | None = None
        self._signal: dict[str, Any] = {}
        self._equipment: dict[str, Any] = {}
        self._profile: dict[str, Any] = {}
        self._decoder_profile_id: str | None = None
        self._decoder_parameters: dict[str, Any] = {}
        self._last_capture_end: datetime | None = None
        self._stopped = False

    def start(self, mission: dict[str, Any], signal: dict[str, Any],
              satellite_name: str, pass_start: datetime, pass_end: datetime,
              profile: dict[str, Any], equipment: dict[str, Any],
              now: datetime | None = None, record: dict[str, Any] | None = None,
              station: tuple[float, float, float] | None = None,
              decoder_profile_id: str | None = None,
              decoder_parameters: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.observation_id is not None:
            raise SegmentExecutionError("A pass is already active in this coordinator")
        current = _utc(now or datetime.now(timezone.utc))
        start = max(_utc(pass_start), current)
        end = _utc(pass_end)
        if end <= start:
            raise SegmentExecutionError("No scheduled pass time remains to capture")
        if not equipment.get("configured"):
            raise SegmentExecutionError("A configured antenna and receiver profile is required")
        if profile.get("backend", "rtl_sdr") != "rtl_sdr":
            raise SegmentExecutionError("Autonomous segmented capture currently supports RTL-SDR only")
        sample_rate = int(profile["sample_rate"])
        plan = plan_capture_segments(
            start, end, sample_rate,
            maximum_duration_seconds=min(int(profile["maximum_duration_seconds"]), 900),
            maximum_bytes=MAX_CAPTURE_BYTES,
        )
        observation_id = int(mission["id"])
        manifest = self.ledger.create(
            observation_id, start.isoformat(), end.isoformat(), plan,
            metadata={
                "satellite_name": satellite_name,
                "satellite_norad_id": str(mission.get("satellite_norad_id") or ""),
                "nominal_frequency_hz": float(signal["frequency_hz"]),
                "sample_rate": sample_rate,
                "backend": "rtl_sdr",
                "decoder_profile_id": decoder_profile_id,
                "decoder_parameters": decoder_parameters or {},
            },
        )
        if any(item["status"] != "planned" for item in manifest["segments"]):
            raise SegmentExecutionError("This pass already has execution history; inspect it instead of recapturing")
        self.observation_id = observation_id
        self._record = record
        self._station = station
        self._signal = dict(signal)
        self._equipment = dict(equipment)
        self._profile = dict(profile)
        self._decoder_profile_id = decoder_profile_id
        self._decoder_parameters = dict(decoder_parameters or {})
        self.segment_index = 0
        self._stopped = False
        return self.tick(current)

    def _frequency(self, now: datetime) -> dict[str, float]:
        nominal = float(self._signal["frequency_hz"])
        result = {
            "nominal_frequency_hz": nominal,
            "corrected_frequency_hz": nominal,
            "doppler_offset_hz": 0.0,
            "range_rate_km_s": 0.0,
        }
        if self._record is not None and self._station is not None:
            result = doppler_corrected_frequency_hz(
                self._record, nominal, self._station[0], self._station[1],
                self._station[2], now,
            )
        frequency = int(round(result["corrected_frequency_hz"]))
        if not _in_band(frequency, self._equipment.get("antenna_bands_hz", [])):
            raise SegmentExecutionError("Doppler-corrected frequency is outside the configured antenna band")
        if not _in_band(frequency, self._equipment.get("receiver_bands_hz", [])):
            raise SegmentExecutionError("Doppler-corrected frequency is outside the configured receiver band")
        return result

    def tick(self, now: datetime | None = None) -> dict[str, Any]:
        current = _utc(now or datetime.now(timezone.utc))
        if self.observation_id is None:
            raise SegmentExecutionError("No pass is active")
        manifest = self.ledger.get(self.observation_id)
        if self.capture_id:
            capture = self.capture_manager.get(self.capture_id)
            if capture.get("status") in {"queued", "capturing"}:
                return self.status()
            segment = manifest["segments"][int(self.segment_index)]
            actual_end = capture.get("completed_at") or current.isoformat()
            actual_start = capture.get("started_at") or segment["start_at"]
            if capture.get("status") == "completed":
                updates = {
                    "status": "captured", "capture_id": self.capture_id,
                    "actual_start_at": actual_start, "actual_end_at": actual_end,
                    "actual_bytes": int(capture.get("actual_bytes") or 0),
                    "capture_path": capture.get("file"),
                    "stop_reason": None,
                }
                self.ledger.update_segment(self.observation_id, int(self.segment_index), updates)
                link_observation_asset(self.data_dir, self.observation_id, "capture", self.capture_id)
                if self._decoder_profile_id:
                    self.ledger.enqueue_decode(
                        self.observation_id, int(self.segment_index), self.capture_id,
                        self._decoder_profile_id, self._decoder_profile_id,
                        self._decoder_parameters,
                    )
                self._last_capture_end = _utc(actual_end)
                self.capture_id = None
                self.segment_index = int(self.segment_index) + 1
                manifest = self.ledger.get(self.observation_id)
            else:
                final_status = "partial" if capture.get("status") == "stopped" else "failed"
                self.ledger.update_segment(self.observation_id, int(self.segment_index), {
                    "status": final_status, "capture_id": self.capture_id,
                    "actual_start_at": actual_start, "actual_end_at": actual_end,
                    "actual_bytes": int(capture.get("actual_bytes") or 0),
                    "capture_path": capture.get("file"),
                    "stop_reason": "capture_stopped" if final_status == "partial" else None,
                    "error": capture.get("error"),
                })
                if capture.get("actual_bytes", 0) > 0:
                    link_observation_asset(self.data_dir, self.observation_id, "capture", self.capture_id)
                self.capture_id = None
                self._stopped = True
                return self.status()

        if self._stopped:
            return self.status()
        manifest = self.ledger.get(self.observation_id)
        if self.segment_index is None or self.segment_index >= len(manifest["segments"]):
            return self.status()
        segment = manifest["segments"][self.segment_index]
        planned_end = _utc(datetime.fromisoformat(segment["end_at"]))
        if current >= planned_end:
            self.ledger.update_segment(self.observation_id, int(self.segment_index), {
                "status": "skipped", "stop_reason": "segment_window_elapsed_before_capture",
            })
            self.segment_index += 1
            return self.tick(current) if self.segment_index < len(manifest["segments"]) else self.status()

        try:
            doppler = self._frequency(current)
            frequency = int(round(doppler["corrected_frequency_hz"]))
            duration = max(1, int((planned_end - current).total_seconds()))
            gap = 0.0
            if self._last_capture_end is not None:
                gap = max(0.0, (current - self._last_capture_end).total_seconds())
            capture = self.capture_manager.start({
                "backend": "rtl_sdr", "frequency_hz": frequency,
                "sample_rate": int(self._profile["sample_rate"]),
                "duration_seconds": duration,
                "gain_db": self._profile.get("gain_db"),
                "frequency_correction_ppm": self._profile.get("frequency_correction_ppm", 0),
            })
            self.capture_id = capture["id"]
            self.ledger.update_segment(self.observation_id, int(self.segment_index), {
                "status": "capturing", "capture_id": self.capture_id,
                "nominal_frequency_hz": doppler["nominal_frequency_hz"],
                "corrected_frequency_hz": frequency,
                "doppler_offset_hz": round(doppler["doppler_offset_hz"], 2),
                "range_rate_km_s": round(doppler["range_rate_km_s"], 6),
                "gap_before_seconds": round(gap, 3),
                "actual_start_at": capture.get("started_at") or current.isoformat(),
            })
            return self.status()
        except (KeyError, TypeError, ValueError, SDRException, SegmentLedgerError) as exc:
            self.ledger.update_segment(self.observation_id, int(self.segment_index), {
                "status": "failed", "error": str(exc), "stop_reason": "segment_start_failed",
            })
            self._stopped = True
            return self.status()

    def stop(self, reason: str = "operator_stop") -> dict[str, Any]:
        if self.observation_id is None:
            return {"state": "idle", "message": "No segmented pass is active."}
        if self.capture_id:
            try:
                self.capture_manager.stop(self.capture_id)
            except KeyError:
                pass
            try:
                deadline = time.monotonic() + 2.0
                capture = self.capture_manager.get(self.capture_id)
                while capture.get("status") in {"queued", "capturing"} and time.monotonic() < deadline:
                    time.sleep(0.05)
                    capture = self.capture_manager.get(self.capture_id)
                final_status = capture.get("status")
                status = ("partial" if final_status == "stopped" else
                          "captured" if final_status == "completed" else "interrupted")
                self.ledger.update_segment(self.observation_id, int(self.segment_index), {
                    "status": status, "capture_id": self.capture_id,
                    "actual_end_at": capture.get("completed_at") or datetime.now(timezone.utc).isoformat(),
                    "actual_bytes": int(capture.get("actual_bytes") or 0),
                    "capture_path": capture.get("file"), "stop_reason": reason,
                    "error": capture.get("error"),
                })
                if capture.get("actual_bytes", 0) > 0:
                    link_observation_asset(self.data_dir, self.observation_id, "capture", self.capture_id)
            except (KeyError, SegmentLedgerError):
                pass
            self.capture_id = None
        manifest = self.ledger.get(self.observation_id)
        for item in manifest["segments"]:
            if item["status"] == "planned":
                self.ledger.update_segment(self.observation_id, int(item["index"]), {
                    "status": "skipped", "stop_reason": reason,
                })
        self._stopped = True
        return self.status(reason)

    def status(self, message: str | None = None) -> dict[str, Any]:
        if self.observation_id is None:
            return {"state": "idle"}
        manifest = self.ledger.get(self.observation_id)
        states = [item["status"] for item in manifest["segments"]]
        if self.capture_id:
            state = "capturing"
        elif self._stopped:
            state = "stopped"
        elif all(item in {"captured", "partial", "failed", "skipped", "interrupted"} for item in states):
            state = "complete"
        else:
            state = "segment_ready"
        return {
            "state": state, "observation_id": self.observation_id,
            "capture_id": self.capture_id, "segment_index": self.segment_index,
            "segment_count": len(manifest["segments"]), "segments": manifest["segments"],
            "decoder_queue": manifest["decoder_queue"],
            "message": message or ("RTL-SDR is recording a pass segment." if state == "capturing"
                                   else "Segment sequence is ready for the next receiver tick."),
        }
