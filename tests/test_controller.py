import json
from datetime import datetime, timedelta, timezone

from orbit.controller import AutonomousMissionController
from orbit.mount import MountSimulator
from orbit.observations import create_observation
from orbit.tracking import SatelliteTracker
from orbit.autonomy import save_equipment_profile, save_signal_catalogue


def test_controller_tracks_only_compatible_scheduled_mission(tmp_path, monkeypatch):
    from orbit import controller, tracking

    now = datetime.now(timezone.utc)
    save_equipment_profile(tmp_path, {
        "antenna_bands_hz": [{"min": 137000000, "max": 138000000}],
        "receiver_bands_hz": [{"min": 137000000, "max": 138000000}],
        "modulations": ["APT"], "polarizations": ["RHCP"], "enabled": True,
    })
    save_signal_catalogue(tmp_path, {"satellites": {"12345": [{
        "frequency_hz": 137500000, "modulation": "APT", "polarization": "RHCP",
        "source": "test source",
    }]}})
    catalogue_path = tmp_path / "satellites" / "catalogue.json"
    catalogue_path.parent.mkdir(parents=True)
    catalogue_path.write_text(json.dumps({"updated_at": now.isoformat(), "satellites": []}))
    create_observation(tmp_path, {
        "satellite_name": "TestSat", "satellite_norad_id": "12345",
        "scheduled_start": (now - timedelta(seconds=20)).isoformat(),
        "scheduled_end": (now + timedelta(minutes=5)).isoformat(),
    })
    pointing = lambda *args, **kwargs: {
        "azimuth_deg": 120.0, "elevation_deg": 35.0, "range_km": 1200.0,
    }
    monkeypatch.setattr(controller, "satellite_pointing", pointing)
    monkeypatch.setattr(tracking, "satellite_pointing", pointing)
    mount = MountSimulator()
    tracker = SatelliteTracker(mount)
    manager = AutonomousMissionController(tracker, tmp_path)
    result = manager.tick(28.6, 77.2, 200,
        [{"OBJECT_NAME": "TestSat", "NORAD_CAT_ID": 12345}], now=now)
    assert result["state"] == "tracking"
    assert result["hardware_connected"] is False
    assert result["reception"] == "not_started_no_receiver_automation"
    manager.set_manual_override()
    assert manager.status()["state"] == "manual_override"
    assert mount.status()["state"] == "stopped"


def test_controller_blocks_when_signal_is_not_compatible(tmp_path, monkeypatch):
    from orbit import controller

    now = datetime.now(timezone.utc)
    save_equipment_profile(tmp_path, {
        "antenna_bands_hz": [{"min": 137000000, "max": 138000000}],
        "receiver_bands_hz": [{"min": 137000000, "max": 138000000}],
        "modulations": ["APT"], "polarizations": ["RHCP"], "enabled": True,
    })
    save_signal_catalogue(tmp_path, {"satellites": {}})
    path = tmp_path / "satellites" / "catalogue.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"updated_at": now.isoformat(), "satellites": []}))
    create_observation(tmp_path, {
        "satellite_name": "Unknown", "satellite_norad_id": "99",
        "scheduled_start": (now - timedelta(seconds=10)).isoformat(),
        "scheduled_end": (now + timedelta(minutes=2)).isoformat(),
    })
    manager = AutonomousMissionController(SatelliteTracker(MountSimulator()), tmp_path)
    result = manager.tick(28.6, 77.2, 200,
        [{"OBJECT_NAME": "Unknown", "NORAD_CAT_ID": 99}], now=now)
    assert result["state"] == "idle"
    assert "compatible verified receive signal" in result["message"]
