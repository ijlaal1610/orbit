from datetime import datetime, timedelta, timezone

import pytest

from orbit.observations import (
    create_observation,
    export_observations,
    list_observations,
    link_observation_asset,
    list_all_observation_assets,
    list_observation_assets,
    unlink_observation_asset,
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


def test_link_capture_and_satdump_product_to_observation(tmp_path):
    observation = create_observation(tmp_path, sample_payload())
    capture = link_observation_asset(tmp_path, observation["id"], "capture", "a1b2c3d4e5f6")
    product = link_observation_asset(
        tmp_path, observation["id"], "product", "0a1b2c3d4e5f6a", "images/weather.png"
    )

    assert capture["asset_type"] == "capture"
    assert capture["relative_path"] == ""
    assert product["relative_path"] == "images/weather.png"
    assert len(list_observation_assets(tmp_path, observation["id"])) == 2
    assert len(list_all_observation_assets(tmp_path)) == 2


def test_observation_asset_link_is_idempotent_and_can_be_removed(tmp_path):
    observation = create_observation(tmp_path, sample_payload())
    first = link_observation_asset(tmp_path, observation["id"], "capture", "a1b2c3d4e5f6")
    second = link_observation_asset(tmp_path, observation["id"], "capture", "a1b2c3d4e5f6")

    assert first["id"] == second["id"]
    assert len(list_observation_assets(tmp_path, observation["id"])) == 1
    assert unlink_observation_asset(tmp_path, observation["id"], first["id"])
    assert list_observation_assets(tmp_path, observation["id"]) == []


def test_observation_asset_link_validation(tmp_path):
    observation = create_observation(tmp_path, sample_payload())
    with pytest.raises(ValueError, match="asset_type"):
        link_observation_asset(tmp_path, observation["id"], "unknown", "a1b2c3d4e5f6")
    with pytest.raises(ValueError, match="identifier"):
        link_observation_asset(tmp_path, observation["id"], "capture", "../outside")
    with pytest.raises(ValueError, match="safe path"):
        link_observation_asset(tmp_path, observation["id"], "product", "a1b2c3d4e5f6", "../outside.png")
    assert link_observation_asset(tmp_path, 999, "capture", "a1b2c3d4e5f6") is None
