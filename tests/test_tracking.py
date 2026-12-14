from datetime import datetime, timezone

import pytest

from orbit.mount import MountSimulator
from orbit.tracking import SatelliteTracker, satellite_pointing

ISS_OMM = {
    "OBJECT_NAME": "ISS (ZARYA)", "OBJECT_ID": "1998-067A", "NORAD_CAT_ID": 25544,
    "EPOCH": "2026-12-14T00:00:00.000000", "MEAN_MOTION": 15.5,
    "ECCENTRICITY": 0.0005, "INCLINATION": 51.6, "RA_OF_ASC_NODE": 120.0,
    "ARG_OF_PERICENTER": 80.0, "MEAN_ANOMALY": 10.0, "EPHEMERIS_TYPE": 0,
    "CLASSIFICATION_TYPE": "U", "ELEMENT_SET_NO": 999, "REV_AT_EPOCH": 1,
    "BSTAR": 0.0001, "MEAN_MOTION_DOT": 0.0, "MEAN_MOTION_DDOT": 0.0,
}


def test_satellite_pointing_returns_valid_angles_and_range():
    result = satellite_pointing(ISS_OMM, 28.6, 77.2, 200,
        datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc))
    assert 0 <= result["azimuth_deg"] < 360
    assert -90 <= result["elevation_deg"] <= 90
    assert result["range_km"] > 0


def test_pointing_rejects_naive_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        satellite_pointing(ISS_OMM, 28.6, 77.2, 200, datetime(2026, 12, 14))


def test_tracker_idle_without_target():
    assert SatelliteTracker(MountSimulator()).update(28.6, 77.2, 200) == {
        "active": False, "reason": None}


def test_tracker_stops_when_below_horizon(monkeypatch):
    from orbit import tracking
    monkeypatch.setattr(tracking, "satellite_pointing", lambda *args: {
        "azimuth_deg": 90.0, "elevation_deg": -2.0, "range_km": 1000.0})
    tracker = SatelliteTracker(MountSimulator())
    tracker.record = ISS_OMM
    result = tracker.update(28.6, 77.2, 200)
    assert result["active"] is False
    assert "below" in result["reason"]


def test_tracker_moves_only_simulated_mount(monkeypatch):
    from orbit import tracking
    monkeypatch.setattr(tracking, "satellite_pointing", lambda *args: {
        "azimuth_deg": 120.0, "elevation_deg": 35.0, "range_km": 1200.0})
    mount = MountSimulator()
    result = SatelliteTracker(mount).start(ISS_OMM, 28.6, 77.2, 200)
    assert result["active"] is True
    assert result["satellite"]["norad_id"] == "25544"
    assert result["mount"]["hardware_connected"] is False
    assert result["mount"]["target"] == {"azimuth_deg": 120.0, "elevation_deg": 35.0}



def test_tracker_does_not_restart_mount_slew_for_unchanged_pointing(monkeypatch):
    from orbit import tracking
    monkeypatch.setattr(tracking, "satellite_pointing", lambda *args: {
        "azimuth_deg": 120.0, "elevation_deg": 35.0, "range_km": 1200.0})
    mount = MountSimulator()
    calls = []
    original_move = mount.move

    def counted_move(azimuth, elevation):
        calls.append((azimuth, elevation))
        return original_move(azimuth, elevation)

    monkeypatch.setattr(mount, "move", counted_move)
    tracker = SatelliteTracker(mount)
    tracker.start(ISS_OMM, 28.6, 77.2, 200)
    tracker.update(28.6, 77.2, 200)
    tracker.update(28.6, 77.2, 200)
    assert len(calls) == 1



def test_doppler_correction_lowers_frequency_for_receding_satellite(monkeypatch):
    from orbit import tracking

    ranges = iter([1000.0, 1010.0])
    monkeypatch.setattr(tracking, "satellite_pointing", lambda *args, **kwargs: {
        "range_km": next(ranges),
    })
    result = tracking.doppler_corrected_frequency_hz(
        {"OBJECT_NAME": "Test"}, 145_800_000, 28.6, 77.2, 200,
        datetime(2026, 12, 14, tzinfo=timezone.utc),
    )
    assert result["range_rate_km_s"] == 5.0
    assert result["corrected_frequency_hz"] < result["nominal_frequency_hz"]
    assert result["doppler_offset_hz"] < 0


def test_doppler_correction_raises_frequency_for_approaching_satellite(monkeypatch):
    from orbit import tracking

    ranges = iter([1010.0, 1000.0])
    monkeypatch.setattr(tracking, "satellite_pointing", lambda *args, **kwargs: {
        "range_km": next(ranges),
    })
    result = tracking.doppler_corrected_frequency_hz(
        {"OBJECT_NAME": "Test"}, 145_800_000, 28.6, 77.2, 200,
        datetime(2026, 12, 14, tzinfo=timezone.utc),
    )
    assert result["range_rate_km_s"] == -5.0
    assert result["corrected_frequency_hz"] > result["nominal_frequency_hz"]
