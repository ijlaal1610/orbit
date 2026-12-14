"""Safe autonomous pass-to-mount orchestration for the software simulator."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orbit.autonomy import load_equipment_profile, load_signal_catalogue, compatible_signals_for_satellite
from orbit.catalogue import catalogue_is_fresh
from orbit.observations import list_observations
from orbit.tracking import SatelliteTracker, satellite_pointing
from orbit.receiver import resolve_decoder_profile


class AutonomousMissionController:
    """Tracks only scheduled, compatible missions using the simulator."""

    def __init__(self, tracker: SatelliteTracker, data_dir: Path, receiver_automation: Any | None = None):
        self.tracker = tracker
        self.data_dir = data_dir
        self.receiver_automation = receiver_automation
        self._lock = threading.RLock()
        self._active_observation_id: int | None = None
        self._manual_override = False
        self._status: dict[str, Any] = {
            "state": "idle", "active_observation_id": None,
            "hardware_connected": False,
            "message": "Waiting for an enabled and configured autonomous mission.",
        }

    def set_manual_override(self) -> None:
        with self._lock:
            self._manual_override = True
            if self._active_observation_id is not None:
                self.tracker.stop("Autonomous tracking paused by manual operator override.")
                self._active_observation_id = None
            if self.receiver_automation:
                receiver_state = self.receiver_automation.status().get("state")
                if receiver_state in {"queued", "capturing", "segment_ready", "decoding"}:
                    self.receiver_automation.stop("Receiver capture stopped by manual operator override.")
            self._status = {"state": "manual_override", "active_observation_id": None,
                "hardware_connected": False,
                "receiver": self.receiver_automation.status() if self.receiver_automation else {"state": "disabled"},
                "message": "Manual control has priority; autonomous tracking is paused for the current pass."}

    def tick(self, latitude: float | None, longitude: float | None,
             elevation_m: float, records: list[dict],
             now: datetime | None = None) -> dict:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._lock:
            profile = load_equipment_profile(self.data_dir)
            if not profile.get("enabled"):
                self._manual_override = False
                self._stop_automatic("Autonomous scheduling is disabled.")
                return self._status
            if not profile.get("configured"):
                self._stop_automatic("Antenna and receiver compatibility profile is not configured.")
                return self._status
            if latitude is None or longitude is None:
                self._stop_automatic("Station coordinates are not configured.")
                return self._status
            if not catalogue_is_fresh(self.data_dir):
                self._stop_automatic("Orbital catalogue is stale; autonomous tracking is paused.")
                return self._status
            mount = self.tracker.mount.status()
            if mount["emergency_stop"]:
                self._stop_automatic("Emergency stop is latched; autonomous tracking is inhibited.")
                return self._status
            if self._manual_override:
                return self._status

            observations = list_observations(self.data_dir, status="planned", limit=1000)
            active = []
            for item in observations:
                try:
                    start = datetime.fromisoformat(item["scheduled_start"].replace("Z", "+00:00"))
                    end = datetime.fromisoformat(item["scheduled_end"].replace("Z", "+00:00"))
                except (TypeError, ValueError, KeyError):
                    continue
                if start <= current <= end:
                    active.append((end, item))
            if not active:
                self._manual_override = False
                self._stop_automatic("No scheduled mission is currently inside its tracking window.")
                return self._status

            _, mission = min(active, key=lambda pair: pair[0])
            norad = str(mission.get("satellite_norad_id") or "")
            record = next((item for item in records if str(item.get("NORAD_CAT_ID")) == norad), None)
            if record is None:
                self._stop_automatic("Scheduled satellite is missing from the fresh orbital catalogue.")
                return self._status
            compatible = compatible_signals_for_satellite(norad, profile, load_signal_catalogue(self.data_dir))
            if not compatible:
                self._stop_automatic("Scheduled satellite no longer has a compatible verified receive signal.")
                return self._status
            pointing = satellite_pointing(record, latitude, longitude, elevation_m, current)
            limits = mount["limits"]
            if pointing["elevation_deg"] <= 0:
                self._stop_automatic("Scheduled satellite is below the local horizon; waiting for visibility.")
                self._status = {"state": "waiting_for_visibility", "active_observation_id": mission["id"],
                    "satellite_norad_id": norad, "hardware_connected": False,
                    "message": "Pass window is active but the satellite is below the local horizon."}
                return self._status
            if not limits["elevation_min_deg"] <= pointing["elevation_deg"] <= limits["elevation_max_deg"]:
                self._stop_automatic("Satellite is outside configured mount elevation limits.")
                self._status = {"state": "blocked", "active_observation_id": mission["id"],
                    "satellite_norad_id": norad, "hardware_connected": False,
                    "message": "Satellite pointing exceeds simulator elevation limits."}
                return self._status

            if self._active_observation_id != mission["id"]:
                result = self.tracker.start(record, latitude, longitude, elevation_m)
                self._active_observation_id = mission["id"] if result.get("active") else None
            else:
                result = self.tracker.update(latitude, longitude, elevation_m)
            receiver_status = {"state": "disabled", "message": "Automatic receiver capture is not configured."}
            if self.receiver_automation:
                pass_end = datetime.fromisoformat(mission["scheduled_end"].replace("Z", "+00:00"))
                satellite_name = str(mission.get("satellite_name") or record.get("OBJECT_NAME", "Unknown"))
                receiver_signal = next(
                    (signal for signal in compatible
                     if resolve_decoder_profile(satellite_name, norad, signal)[0]),
                    compatible[0],
                )
                receiver_status = self.receiver_automation.tick(
                    mission, receiver_signal, satellite_name, pass_end, now=current,
                    record=record, station=(latitude, longitude, elevation_m),
                )
            self._status = {
                "state": "tracking" if result.get("active") else "waiting_for_visibility",
                "active_observation_id": mission["id"],
                "satellite_norad_id": norad,
                "satellite_name": mission.get("satellite_name"),
                "pointing": result.get("pointing", pointing),
                "mount": result.get("mount"),
                "hardware_connected": False,
                "receiver": receiver_status,
                "reception": receiver_status.get("state", "disabled"),
                "message": "Autonomous simulated mount tracking is active. Receiver state is reported separately.",
            }
            return self._status

    def _stop_automatic(self, reason: str) -> None:
        if self._active_observation_id is not None:
            self.tracker.stop(reason)
        self._active_observation_id = None
        receiver_status = self.receiver_automation.status() if self.receiver_automation else {"state": "disabled"}
        if self.receiver_automation and hasattr(self.receiver_automation, "process_decoder_queue"):
            self.receiver_automation.process_decoder_queue()
            receiver_status = self.receiver_automation.status()
        if self.receiver_automation and receiver_status.get("state") in {"queued", "capturing", "segment_ready", "decoding"}:
            receiver_status = self.receiver_automation.stop(reason)
        if not self._manual_override:
            self._status = {"state": "idle", "active_observation_id": None,
                "hardware_connected": False, "receiver": receiver_status, "message": reason}

    def status(self) -> dict:
        with self._lock:
            return dict(self._status)
