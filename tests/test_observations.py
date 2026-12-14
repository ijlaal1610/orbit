from datetime import datetime, timedelta, timezone

import pytest

from orbit.observations import (
    create_observation,
    export_observations,
    list_observations,
    update_observation,
)


def sample_payload():
    start = datetime.now(timezone.utc) + timedelta(hours=1)
    end = start + timedelta(minutes=10)
    return {
        "satellite_name": "ISS (ZARYA)",
        "satellite_norad_id": "25544",
        "scheduled_start": start.isoformat(),
        "scheduled_end": end.isoformat(),
        "notes": "Test observation",
        "orbital_epoch": "2026-12-14T00:00:00Z",
    }


def test_create_and_list_observation(tmp_path):
    created = create_observation(tmp_path, sample_payload())
    assert created["satellite_name"] == "ISS (ZARYA)"
    assert created["status"] == "planned"
    assert len(list_observations(tmp_path)) == 1


def test_rejects_naive_schedule_datetime(tmp_path):
    payload = sample_payload()
    payload["scheduled_start"] = "2026-12-14T12:00:00"
    with pytest.raises(ValueError, match="timezone"):
        create_observation(tmp_path, payload)


def test_rejects_end_before_start(tmp_path):
    payload = sample_payload()
    payload["scheduled_end"] = payload["scheduled_start"]
    with pytest.raises(ValueError, match="after"):
        create_observation(tmp_path, payload)


def test_update_status_and_notes(tmp_path):
    created = create_observation(tmp_path, sample_payload())
    updated = update_observation(tmp_path, created["id"], {"status": "completed", "notes": "Captured"})
    assert updated["status"] == "completed"
    assert updated["notes"] == "Captured"


def test_export_csv_and_json(tmp_path):
    create_observation(tmp_path, sample_payload())
    csv_text, csv_type = export_observations(tmp_path, "csv")
    json_text, json_type = export_observations(tmp_path, "json")
    assert "satellite_name" in csv_text
    assert "ISS (ZARYA)" in json_text
    assert csv_type.startswith("text/csv")
    assert json_type == "application/json"


def test_update_missing_observation_returns_none(tmp_path):
    assert update_observation(tmp_path, 999, {"status": "completed"}) is None
