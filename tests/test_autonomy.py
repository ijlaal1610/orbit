from datetime import datetime, timedelta, timezone

import pytest

from orbit import autonomy
from orbit.autonomy import AutonomyError, evaluate_opportunities, load_equipment_profile, save_equipment_profile, save_signal_catalogue

NOW = datetime.now(timezone.utc) + timedelta(minutes=5)


def profile_dict():
    return {
        "configured": True, "antenna_bands_hz": [{"min": 137000000, "max": 138000000}],
        "receiver_bands_hz": [{"min": 137000000, "max": 138000000}],
        "modulations": ["APT"], "polarizations": ["RHCP"], "minimum_elevation_deg": 10,
        "maximum_missions_per_run": 10,
    }


def test_default_profile_is_unconfigured_and_disabled(tmp_path):
    profile = load_equipment_profile(tmp_path)
    assert profile["configured"] is False
    assert profile["enabled"] is False


def test_profile_requires_valid_positive_frequency_ranges(tmp_path):
    with pytest.raises(AutonomyError, match="positive min and max"):
        save_equipment_profile(tmp_path, {"antenna_bands_hz": [{"min": 0, "max": 138000000}]})


def test_profile_persists_receive_only_capabilities(tmp_path):
    profile = save_equipment_profile(tmp_path, {
        "antenna_bands_hz": [{"min": 137000000, "max": 138000000}],
        "receiver_bands_hz": [{"min": 137000000, "max": 138000000}],
        "modulations": ["APT"], "polarizations": ["RHCP"], "enabled": True,
    })
    assert profile["configured"] is True
    assert profile["enabled"] is True
    assert profile["mode"] == "receive_only"
    assert load_equipment_profile(tmp_path)["receiver_bands_hz"] == profile["receiver_bands_hz"]


def test_signal_catalogue_rejects_non_numeric_norad_ids(tmp_path):
    with pytest.raises(AutonomyError, match="numeric NORAD"):
        save_signal_catalogue(tmp_path, {"satellites": {"ISS": []}})


def test_evaluation_blocks_when_profile_is_unconfigured():
    result = evaluate_opportunities([], 28.6, 77.2, 200, {"configured": False}, {"satellites": {}})
    assert result["eligible_count"] == 0
    assert "Configure antenna" in result["blocked_reason"]


def test_evaluation_only_keeps_fully_compatible_signals(monkeypatch):
    record = {"OBJECT_NAME": "TestSat", "NORAD_CAT_ID": 12345}
    monkeypatch.setattr(autonomy, "predict_passes", lambda *args, **kwargs: [{
        "name": "TestSat", "norad_id": "12345", "rise": NOW.isoformat(),
        "culmination": (NOW + timedelta(minutes=5)).isoformat(),
        "set": (NOW + timedelta(minutes=10)).isoformat(), "orbital_epoch": "epoch",
    }])
    monkeypatch.setattr(autonomy, "satellite_pointing", lambda *args, **kwargs: {"elevation_deg": 48.2})
    signals = {"satellites": {"12345": [
        {"frequency_hz": 137500000, "modulation": "APT", "polarization": "RHCP", "source": "test fixture"},
        {"frequency_hz": 145800000, "modulation": "FM", "polarization": "RHCP", "source": "test fixture"},
    ]}}
    result = evaluate_opportunities([record], 28.6, 77.2, 200, profile_dict(), signals)
    assert result["eligible_count"] == 1
    assert len(result["candidates"][0]["compatible_signals"]) == 1
    assert result["candidates"][0]["maximum_elevation_deg"] == 48.2


def test_evaluation_rejects_satellite_without_signal_metadata(monkeypatch):
    monkeypatch.setattr(autonomy, "predict_passes", lambda *args, **kwargs: [{
        "name": "Unknown", "norad_id": "99", "rise": NOW.isoformat(),
        "culmination": (NOW + timedelta(minutes=2)).isoformat(),
        "set": (NOW + timedelta(minutes=4)).isoformat(),
    }])
    result = evaluate_opportunities([{"OBJECT_NAME": "Unknown", "NORAD_CAT_ID": 99}],
        28.6, 77.2, 200, profile_dict(), {"satellites": {}})
    assert result["eligible_count"] == 0
    assert result["rejected_count"] == 1



def test_signal_catalogue_requires_verification_source(tmp_path):
    with pytest.raises(AutonomyError, match="verification source"):
        save_signal_catalogue(tmp_path, {"satellites": {"25544": [
            {"frequency_hz": 145800000, "modulation": "FM", "polarization": "RHCP"}
        ]}})


def test_signal_catalogue_persists_verified_signal(tmp_path):
    saved = save_signal_catalogue(tmp_path, {"satellites": {"25544": [
        {"frequency_hz": 145800000, "modulation": "FM", "polarization": "RHCP",
         "source": "operator verified datasheet"}
    ]}})
    assert saved["satellites"]["25544"][0]["source"] == "operator verified datasheet"



def test_scheduler_advances_past_previously_scheduled_top_candidate(tmp_path):
    from orbit.autonomy import schedule_opportunities
    from orbit.observations import list_observations

    now = datetime.now(timezone.utc)
    candidates = []
    for index in range(2):
        rise = now + timedelta(hours=index + 1)
        culmination = rise + timedelta(minutes=3)
        setting = rise + timedelta(minutes=6)
        candidates.append({
            "satellite_name": f"Satellite {index}", "norad_id": str(70000 + index),
            "rise": rise.isoformat(), "culmination": culmination.isoformat(),
            "set": setting.isoformat(), "orbital_epoch": "test epoch",
            "minimum_elevation_deg": 10, "score": 100 - index,
        })
    profile = {"maximum_missions_per_run": 1}
    first = schedule_opportunities(tmp_path, {"candidates": candidates}, profile)
    second = schedule_opportunities(tmp_path, {"candidates": candidates}, profile)
    assert len(first["created"]) == 1
    assert len(second["created"]) == 1
    assert len(second["duplicates"]) == 1
    assert len(list_observations(tmp_path)) == 2
