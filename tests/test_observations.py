from datetime import datetime, timedelta, timezone

import pytest

from orbit.observations import (
    create_observation,
    create_observations_from_passes,
    export_observations,
    get_observation_intelligence,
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
        tmp_path, observation["id"], "product", "0a1b2c3d4e5f", "images/weather.png"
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


def sample_pass():
    rise = datetime.now(timezone.utc) + timedelta(hours=2)
    peak = rise + timedelta(minutes=5)
    setting = rise + timedelta(minutes=10)
    return {
        "name": "NOAA 19",
        "norad_id": "33591",
        "rise": rise.isoformat(),
        "culmination": peak.isoformat(),
        "set": setting.isoformat(),
        "minimum_elevation_deg": 10,
        "orbital_epoch": "2026-12-14T00:00:00Z",
    }


def test_schedule_selected_passes_and_prevent_duplicates(tmp_path):
    predicted = sample_pass()
    first = create_observations_from_passes(tmp_path, [predicted])
    second = create_observations_from_passes(tmp_path, [predicted])

    assert len(first["created"]) == 1
    assert first["created"][0]["satellite_name"] == "NOAA 19"
    assert first["created"][0]["status"] == "planned"
    assert len(second["created"]) == 0
    assert len(second["duplicates"]) == 1
    assert len(list_observations(tmp_path)) == 1


def test_schedule_multiple_selected_passes_and_ignore_repeated_selection(tmp_path):
    first_pass = sample_pass()
    second_pass = sample_pass()
    second_pass["norad_id"] = "33591"
    second_pass["rise"] = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat()
    second_pass["culmination"] = (datetime.now(timezone.utc) + timedelta(hours=4, minutes=5)).isoformat()
    second_pass["set"] = (datetime.now(timezone.utc) + timedelta(hours=4, minutes=10)).isoformat()

    result = create_observations_from_passes(tmp_path, [first_pass, first_pass, second_pass])

    assert len(result["created"]) == 2
    assert result["duplicates"] == []
    assert len(list_observations(tmp_path)) == 2


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"norad_id": "../bad"}, "numeric NORAD"),
        ({"rise": "2026-12-14T12:00:00"}, "timezone"),
        ({"set": "2026-12-14T12:00:00Z"}, "after rise"),
        ({"minimum_elevation_deg": 95}, "between 0 and 90"),
    ],
)
def test_schedule_pass_validation(tmp_path, changes, message):
    predicted = sample_pass()
    predicted.update(changes)
    with pytest.raises(ValueError, match=message):
        create_observations_from_passes(tmp_path, [predicted])


def test_schedule_passes_requires_selection_and_limits_batch(tmp_path):
    with pytest.raises(ValueError, match="at least one"):
        create_observations_from_passes(tmp_path, [])
    with pytest.raises(ValueError, match="maximum of 100"):
        create_observations_from_passes(tmp_path, [sample_pass()] * 101)

def test_mission_intelligence_classifies_sessions_without_mutating_status(tmp_path):
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)

    def payload(name, start, end, status="planned"):
        return {"satellite_name": name, "scheduled_start": start.isoformat(),
                "scheduled_end": end.isoformat(), "status": status}

    past = create_observation(tmp_path, payload("NOAA 18", now - timedelta(hours=2), now - timedelta(hours=1)))
    upcoming = create_observation(tmp_path, payload("ISS", now + timedelta(hours=1), now + timedelta(hours=1, minutes=10)))
    active = create_observation(tmp_path, payload("NOAA 19", now - timedelta(minutes=2), now + timedelta(minutes=8), "observing"))
    completed = create_observation(tmp_path, payload("METEOR", now - timedelta(days=1), now - timedelta(days=1) + timedelta(minutes=10), "completed"))
    skipped = create_observation(tmp_path, payload("NOAA 15", now + timedelta(days=1), now + timedelta(days=1, minutes=10), "skipped"))
    link_observation_asset(tmp_path, upcoming["id"], "capture", "a1b2c3d4e5f6")

    result = get_observation_intelligence(tmp_path, now=now)

    assert result["counts"] == {
        "total": 5, "planned": 2, "upcoming": 1, "in_window": 0,
        "active": 1, "completed": 1, "missed": 1, "skipped": 1, "linked_assets": 1,
    }
    states = {item["id"]: item["mission_state"] for item in result["timeline"]}
    assert states[past["id"]] == "missed"
    assert states[upcoming["id"]] == "upcoming"
    assert states[active["id"]] == "observing"
    assert states[completed["id"]] == "completed"
    assert states[skipped["id"]] == "skipped"
    assert result["next_observation"]["id"] == upcoming["id"]
    stored_past = next(item for item in list_observations(tmp_path, limit=10) if item["id"] == past["id"])
    assert stored_past["status"] == "planned"


def test_mission_intelligence_handles_empty_database_and_limit_validation(tmp_path):
    result = get_observation_intelligence(tmp_path)
    assert result["counts"]["total"] == 0
    assert result["timeline"] == []
    assert result["next_observation"] is None
    with pytest.raises(ValueError, match="between 1 and 500"):
        get_observation_intelligence(tmp_path, limit=0)

