"""Skyfield-based topocentric pointing and software mount tracking."""

from __future__ import annotations

from datetime import datetime, timezone
import threading
from typing import Any

from skyfield.api import load, wgs84

from orbit.mount import MountSafetyError, MountSimulator
from orbit.passes import _satellite


def satellite_pointing(record: dict[str, Any], latitude: float, longitude: float,
                       elevation_m: float, moment: datetime | None = None) -> dict:
    """Calculate topocentric azimuth/elevation and range for a satellite."""
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Invalid observer coordinates")
    moment = moment or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        raise ValueError("moment must be timezone-aware")
    ts = load.timescale()
    satellite = _satellite(record, ts)
    observer = wgs84.latlon(latitude, longitude, elevation_m=elevation_m)
    sky_time = ts.from_datetime(moment.astimezone(timezone.utc))
    altitude, azimuth, distance = (satellite - observer).at(sky_time).altaz()
    return {"azimuth_deg": round(float(azimuth.degrees) % 360.0, 4),
            "elevation_deg": round(float(altitude.degrees), 4),
            "range_km": round(float(distance.km), 3),
            "calculated_at": moment.astimezone(timezone.utc).isoformat()}


class SatelliteTracker:
    """Poll-driven tracker that updates only the software mount simulator."""

    def __init__(self, mount: MountSimulator):
        self.mount = mount
        self.record: dict[str, Any] | None = None
        self.reason: str | None = None
        self._lock = threading.RLock()

    def start(self, record: dict[str, Any], latitude: float, longitude: float,
              elevation_m: float) -> dict:
        with self._lock:
            self.record = record
            self.reason = None
            return self.update(latitude, longitude, elevation_m)

    def update(self, latitude: float, longitude: float, elevation_m: float) -> dict:
        with self._lock:
            if self.record is None:
                return {"active": False, "reason": self.reason}
            pointing = satellite_pointing(self.record, latitude, longitude, elevation_m)
            if pointing["elevation_deg"] <= 0:
                return self.stop("Satellite is below the local horizon; tracking stopped.")
            status = self.mount.status()
            limits = status["limits"]
            if not limits["elevation_min_deg"] <= pointing["elevation_deg"] <= limits["elevation_max_deg"]:
                return self.stop("Satellite elevation is outside simulator soft limits; tracking stopped.")
            try:
                target = status["target"]
                azimuth_delta = (pointing["azimuth_deg"] - target["azimuth_deg"] + 180.0) % 360.0 - 180.0
                elevation_delta = pointing["elevation_deg"] - target["elevation_deg"]
                if abs(azimuth_delta) >= 0.15 or abs(elevation_delta) >= 0.15:
                    mount_status = self.mount.move(pointing["azimuth_deg"], pointing["elevation_deg"])
                else:
                    mount_status = status
            except MountSafetyError:
                self.stop("Mount safety interlock prevented tracking.")
                raise
            return {"active": True,
                    "satellite": {"name": self.record.get("OBJECT_NAME", "Unknown"),
                                  "norad_id": str(self.record.get("NORAD_CAT_ID", ""))},
                    "orbital_epoch": self.record.get("EPOCH"),
                    "pointing": pointing, "mount": mount_status}

    def stop(self, reason: str = "Tracking stopped by operator.") -> dict:
        with self._lock:
            self.record = None
            self.reason = reason
            return {"active": False, "reason": reason, "mount": self.mount.stop()}
