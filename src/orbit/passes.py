"""Satellite position and pass prediction using Skyfield and OMM records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from skyfield.api import EarthSatellite, load, wgs84


def _satellite(record: dict[str, Any], timescale: Any) -> EarthSatellite:
    return EarthSatellite.from_omm(timescale, record, name=record.get("OBJECT_NAME", "Unknown"))


def predict_passes(
    records: list[dict[str, Any]],
    latitude: float,
    longitude: float,
    elevation_m: float,
    start: datetime | None = None,
    hours: float = 24,
    minimum_elevation: float = 10,
) -> list[dict[str, Any]]:
    """Return rise, culmination and set events above a minimum elevation."""
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Invalid observer coordinates")
    if not 0 < hours <= 168:
        raise ValueError("hours must be greater than 0 and at most 168")
    if not 0 <= minimum_elevation <= 90:
        raise ValueError("minimum_elevation must be between 0 and 90")

    start = start or datetime.now(timezone.utc)
    if start.tzinfo is None:
        raise ValueError("start must be timezone-aware")

    ts = load.timescale()
    observer = wgs84.latlon(latitude, longitude, elevation_m=elevation_m)
    t0 = ts.from_datetime(start.astimezone(timezone.utc))
    t1 = ts.from_datetime((start + timedelta(hours=hours)).astimezone(timezone.utc))
    results: list[dict[str, Any]] = []

    for record in records:
        try:
            satellite = _satellite(record, ts)
            times, events = satellite.find_events(
                observer, t0, t1, altitude_degrees=minimum_elevation
            )
            current: dict[str, Any] = {}
            for time, event in zip(times, events):
                event_time = time.utc_datetime().isoformat()
                if event == 0:
                    current = {"rise": event_time}
                elif event == 1 and current:
                    current["culmination"] = event_time
                elif event == 2 and current:
                    current["set"] = event_time
                    current.update({
                        "name": record.get("OBJECT_NAME", "Unknown"),
                        "norad_id": str(record.get("NORAD_CAT_ID", "")),
                        "minimum_elevation_deg": minimum_elevation,
                    })
                    results.append(current)
                    current = {}
        except (ValueError, TypeError, KeyError):
            continue

    return sorted(results, key=lambda item: item["rise"])
