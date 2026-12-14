import time

import pytest

from orbit.sdr import CaptureManager, SDRException, _validate_config
from orbit.satdump import PIPELINE_PATTERN, SatDumpException, SatDumpManager, get_satdump_profile, list_satdump_profiles, validate_profile_parameters


def test_capture_config_limits_frequency_and_size():
    with pytest.raises(SDRException):
        _validate_config({"frequency_hz": 0})
    with pytest.raises(SDRException):
        _validate_config({"duration_seconds": 901})
    with pytest.raises(SDRException):
        _validate_config({"sample_rate": 2_400_000, "duration_seconds": 60})
    assert _validate_config({"duration_seconds": 480, "sample_rate": 250_000})["estimated_bytes"] == 240_000_000
    with pytest.raises(SDRException):
        _validate_config({"frequency_correction_ppm": 101})


def test_simulated_capture_is_labelled_and_saved(tmp_path):
    manager = CaptureManager(tmp_path)
    job = manager.start({"backend": "simulated", "frequency_hz": 145_800_000, "sample_rate": 250_000, "duration_seconds": 1})
    deadline = time.time() + 5
    while time.time() < deadline:
        job = manager.get(job["id"])
        if job["status"] in {"completed", "failed"}:
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job.get("error")
    assert job["actual_bytes"] == 500_000
    assert "Synthetic" in job["description"]
    assert manager.file_path(job["id"]).is_file()


def test_only_one_capture_can_run_at_a_time(tmp_path):
    manager = CaptureManager(tmp_path)
    manager.start({"backend": "simulated", "sample_rate": 250_000, "duration_seconds": 10})
    with pytest.raises(SDRException, match="one capture"):
        manager.start({"backend": "simulated", "sample_rate": 250_000, "duration_seconds": 1})


def test_simulated_capture_produces_analyzable_signal(tmp_path):
    manager = CaptureManager(tmp_path)
    job = manager.start({"backend": "simulated", "frequency_hz": 145_800_000, "sample_rate": 250_000, "duration_seconds": 1})
    deadline = time.time() + 5
    while time.time() < deadline:
        job = manager.get(job["id"])
        if job["status"] in {"completed", "failed"}:
            break
        time.sleep(0.05)
    assert job["status"] == "completed"
    analysis = manager.spectrum(job["id"])
    assert analysis["simulated"] is True
    assert len(analysis["spectrum_db"]) == 256
    assert len(analysis["waterfall_db"]) > 0
    peak_index = max(range(256), key=analysis["spectrum_db"].__getitem__)
    assert abs(analysis["frequency_offsets_hz"][peak_index] - 30_000) < 3_000




class _RealCaptureStub:
    def get(self, capture_id):
        return {"id": capture_id, "backend": "rtl_sdr", "sample_rate": 250_000}

    def file_path(self, capture_id):
        return self.path


def test_satdump_rejects_simulated_recordings(tmp_path, monkeypatch):
    from orbit import satdump as satdump_module

    monkeypatch.setattr(satdump_module.shutil, "which", lambda _: "/usr/bin/satdump")
    manager = SatDumpManager(tmp_path)

    class SimulatedCapture:
        def get(self, capture_id):
            return {"id": capture_id, "backend": "simulated", "sample_rate": 250_000}

        def file_path(self, capture_id):
            path = tmp_path / "capture.cu8"
            path.write_bytes(b"\\x00\\x00")
            return path

    with pytest.raises(SatDumpException, match="simulated I/Q"):
        manager.start(SimulatedCapture(), "fake-id", "noaa_apt")


def test_satdump_validates_pipeline_identifier(tmp_path, monkeypatch):
    from orbit import satdump as satdump_module

    monkeypatch.setattr(satdump_module.shutil, "which", lambda _: "/usr/bin/satdump")
    manager = SatDumpManager(tmp_path)
    with pytest.raises(SatDumpException, match="pipeline_id"):
        manager.start(_RealCaptureStub(), "capture-id", "../../unsafe")


def test_satdump_builds_safe_offline_command(tmp_path, monkeypatch):
    from orbit import satdump as satdump_module

    monkeypatch.setattr(satdump_module.shutil, "which", lambda _: "/usr/bin/satdump")
    stub = _RealCaptureStub()
    stub.path = tmp_path / "real-capture.cu8"
    stub.path.write_bytes(b"\\x00" * 8192)
    commands = []

    def fake_run(command, **kwargs):
        commands.append(command)
        class Result:
            returncode = 0
            stdout = "processed"
            stderr = ""
        return Result()

    monkeypatch.setattr(satdump_module.subprocess, "run", fake_run)
    manager = SatDumpManager(tmp_path)
    job = manager.start(stub, "capture-id", "noaa_apt", profile_id="noaa_apt", parameters={"satellite_number": "19", "align_timestamps": True})
    deadline = time.time() + 3
    while time.time() < deadline:
        job = manager.get(job["id"])
        if job["status"] in {"completed", "failed"}:
            break
        time.sleep(0.01)
    assert job["status"] == "completed", job.get("error")
    assert job["profile_id"] == "noaa_apt"
    assert job["profile_name"] == "NOAA APT"
    assert job["parameters"] == {"satellite_number": "19", "align_timestamps": True}
    assert "--satellite_number=19" in commands[0]
    assert "--align_timestamps=True" in commands[0]
    assert commands[0][:4] == ["/usr/bin/satdump", "pipeline", "noaa_apt", "baseband"]
    assert "--baseband_format" in commands[0]
    assert commands[0][commands[0].index("--baseband_format") + 1] == "cu8"


def test_satdump_profiles_have_unique_ids_and_documented_pipeline_names():
    profiles = list_satdump_profiles()
    assert len(profiles) >= 4
    assert len({profile["id"] for profile in profiles}) == len(profiles)
    assert len({profile["pipeline_id"] for profile in profiles}) == len(profiles)
    assert all(profile["input_format"] == "cu8" for profile in profiles)
    assert all(profile["docs_url"].startswith("https://docs.satdump.org/") for profile in profiles)


def test_satdump_profile_lookup_rejects_unknown_profile():
    with pytest.raises(SatDumpException, match="Unknown SatDump profile"):
        get_satdump_profile("not_a_real_profile")


def test_satdump_rejects_profile_pipeline_mismatch(tmp_path, monkeypatch):
    from orbit import satdump as satdump_module

    monkeypatch.setattr(satdump_module.shutil, "which", lambda _: "/usr/bin/satdump")
    manager = SatDumpManager(tmp_path)
    with pytest.raises(SatDumpException, match="does not match"):
        manager.start(_RealCaptureStub(), "capture-id", "noaa_apt", profile_id="meteor_m2_lrpt")


def test_satdump_profile_parameters_are_validated():
    profile = get_satdump_profile("noaa_apt")
    assert validate_profile_parameters(profile, {"satellite_number": "18", "max_crop_stddev": 400}) == {
        "satellite_number": "18",
        "max_crop_stddev": 400,
    }
    with pytest.raises(SatDumpException, match="must be one of"):
        validate_profile_parameters(profile, {"satellite_number": "99"})
    with pytest.raises(SatDumpException, match="outside the permitted range"):
        validate_profile_parameters(profile, {"max_crop_stddev": 20000})
    with pytest.raises(SatDumpException, match="Unsupported parameter"):
        validate_profile_parameters(profile, {"not_a_pipeline_option": True})


def test_satdump_pipeline_pattern_accepts_official_hyphenated_pipeline_ids():
    assert PIPELINE_PATTERN.fullmatch("meteor_m2-x_lrpt")
    assert PIPELINE_PATTERN.fullmatch("meteor_m2-x_lrpt_80k")
    assert not PIPELINE_PATTERN.fullmatch("../../unsafe")


def test_satdump_profile_parameters_must_be_an_object():
    profile = get_satdump_profile("noaa_apt")
    with pytest.raises(SatDumpException, match="JSON object"):
        validate_profile_parameters(profile, [])
