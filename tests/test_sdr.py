import time

import pytest

from orbit.sdr import CaptureManager, SDRException, _validate_config


def test_capture_config_limits_frequency_and_size():
    with pytest.raises(SDRException):
        _validate_config({"frequency_hz": 0})
    with pytest.raises(SDRException):
        _validate_config({"duration_seconds": 61})
    with pytest.raises(SDRException):
        _validate_config({"sample_rate": 2_400_000, "duration_seconds": 60})


def test_simulated_capture_is_labelled_and_saved(tmp_path):
    manager = CaptureManager(tmp_path)
    job = manager.start({"backend": "simulated", "frequency_hz": 145_800_000, "sample_rate": 250_000, "duration_seconds": 1})
    deadline = time.time() + 5
    while time.time() < deadline:
        job = manager.get(job["id"])
        if job["status"] in {"completed", "failed"}:
            break
        time.sleep(0.05)
    assert job["status"] == "completed"
    assert job["actual_bytes"] == 500_000
    assert "Synthetic" in job["description"]
    assert manager.file_path(job["id"]).is_file()


def test_only_one_capture_can_run_at_a_time(tmp_path):
    manager = CaptureManager(tmp_path)
    manager.start({"backend": "simulated", "sample_rate": 250_000, "duration_seconds": 10})
    with pytest.raises(SDRException, match="one capture"):
        manager.start({"backend": "simulated", "sample_rate": 250_000, "duration_seconds": 1})
