from datetime import datetime, timedelta, timezone

from orbit.segment_runner import SegmentCaptureCoordinator
from orbit.segment_store import SegmentLedger
from orbit.observations import create_observation, list_observation_assets


class FakeCaptureManager:
    def __init__(self):
        self.jobs = {}
        self.started = []

    def start(self, payload):
        capture_id = f"{len(self.started) + 1:012x}"
        job = {"id": capture_id, "status": "capturing", "started_at": datetime.now(timezone.utc).isoformat(),
               "backend": "rtl_sdr", "file": f"capture-{capture_id}.cu8", **payload}
        self.started.append(job)
        self.jobs[capture_id] = job
        return job

    def get(self, capture_id):
        return dict(self.jobs[capture_id])

    def complete(self, capture_id, end):
        self.jobs[capture_id].update({"status": "completed", "completed_at": end.isoformat(),
                                      "actual_bytes": 1000})

    def stop(self, capture_id):
        self.jobs[capture_id].update({"status": "stopped", "completed_at": datetime.now(timezone.utc).isoformat()})
        return self.get(capture_id)


def _setup(tmp_path):
    start = datetime(2026, 12, 14, 10, tzinfo=timezone.utc)
    end = start + timedelta(seconds=1000)
    mission = create_observation(tmp_path, {
        "satellite_name": "NOAA 19", "satellite_norad_id": "33591",
        "scheduled_start": start.isoformat(), "scheduled_end": end.isoformat(),
    })
    profile = {"backend": "rtl_sdr", "sample_rate": 250000, "maximum_duration_seconds": 480,
               "gain_db": None, "frequency_correction_ppm": 0}
    equipment = {"configured": True,
        "antenna_bands_hz": [{"min": 137000000, "max": 138000000}],
        "receiver_bands_hz": [{"min": 137000000, "max": 138000000}]}
    signal = {"frequency_hz": 137500000, "modulation": "APT"}
    return start, end, mission, profile, equipment, signal


def test_runner_executes_segments_sequentially_and_queues_decoding(tmp_path):
    start, end, mission, profile, equipment, signal = _setup(tmp_path)
    capture = FakeCaptureManager()
    runner = SegmentCaptureCoordinator(tmp_path, capture)
    first = runner.start(mission, signal, "NOAA 19", start, end, profile, equipment,
                         now=start, decoder_profile_id="noaa_apt",
                         decoder_parameters={"satellite_number": "19"})
    assert first["state"] == "capturing"
    assert first["segment_count"] == 3
    assert len(capture.started) == 1
    capture.complete(capture.started[0]["id"], start + timedelta(seconds=480))
    second = runner.tick(start + timedelta(seconds=480))
    assert second["state"] == "capturing"
    assert second["segment_index"] == 1
    assert len(capture.started) == 2
    capture.complete(capture.started[1]["id"], start + timedelta(seconds=960))
    third = runner.tick(start + timedelta(seconds=960))
    assert third["state"] == "capturing"
    assert third["segment_index"] == 2
    capture.complete(capture.started[2]["id"], end)
    finished = runner.tick(end)
    assert finished["state"] == "complete"
    assert [item["status"] for item in finished["segments"]] == ["captured"] * 3
    assert len(finished["decoder_queue"]) == 3
    assert [item["segment_index"] for item in finished["decoder_queue"]] == [0, 1, 2]
    assets = list_observation_assets(tmp_path, mission["id"])
    assert len([item for item in assets if item["asset_type"] == "capture"]) == 3


def test_runner_records_gap_between_segments_and_stops_on_failed_capture(tmp_path):
    start, end, mission, profile, equipment, signal = _setup(tmp_path)
    capture = FakeCaptureManager()
    runner = SegmentCaptureCoordinator(tmp_path, capture)
    runner.start(mission, signal, "NOAA 19", start, end, profile, equipment, now=start)
    capture.complete(capture.started[0]["id"], start + timedelta(seconds=482))
    next_state = runner.tick(start + timedelta(seconds=485))
    assert next_state["state"] == "capturing"
    assert next_state["segments"][1]["gap_before_seconds"] == 3
    capture.jobs[capture.started[1]["id"]].update({"status": "failed", "error": "device disconnected"})
    failed = runner.tick(start + timedelta(seconds=490))
    assert failed["state"] == "stopped"
    assert failed["segments"][1]["status"] == "failed"


def test_runner_rejects_duplicate_pass_execution_and_band_violation(tmp_path):
    start, end, mission, profile, equipment, signal = _setup(tmp_path)
    capture = FakeCaptureManager()
    ledger = SegmentLedger(tmp_path)
    runner = SegmentCaptureCoordinator(tmp_path, capture, ledger)
    runner.start(mission, signal, "NOAA 19", start, end, profile, equipment, now=start)
    second = SegmentCaptureCoordinator(tmp_path, capture, ledger)
    import pytest
    from orbit.segment_runner import SegmentExecutionError
    with pytest.raises(SegmentExecutionError, match="execution history"):
        second.start(mission, signal, "NOAA 19", start, end, profile, equipment, now=start)
    runner.stop()
    narrow = {**equipment, "receiver_bands_hz": [{"min": 140000000, "max": 141000000}]}
    other_mission = {**mission, "id": mission["id"] + 1}
    # The out-of-band start is recorded as a failed segment, never tuned.
    other = SegmentCaptureCoordinator(tmp_path, capture)
    result = other.start(other_mission, signal, "NOAA 19", start, end, profile, narrow, now=start)
    assert result["state"] == "stopped"
    assert len(capture.started) == 1
