from datetime import datetime, timedelta, timezone

from orbit.autonomy import save_receiver_profile, save_equipment_profile
from orbit.receiver import ReceiverAutomation, resolve_decoder_profile
from orbit.observations import create_observation, list_observation_assets


class FakeCaptureManager:
    def __init__(self):
        self.started = []
        self.job = None

    def start(self, payload):
        self.started.append(payload)
        self.job = {"id": "abcdef123456", "status": "capturing", **payload}
        return self.job

    def get(self, capture_id):
        return {**self.job, "status": "completed", "backend": "rtl_sdr",
                "started_at": datetime.now(timezone.utc).isoformat(),
                "actual_bytes": 1000000}

    def stop(self, capture_id):
        return {"id": capture_id, "status": "stopped"}


class FakeSatDumpManager:
    def __init__(self, data_dir):
        self.job_dir = data_dir / "satdump"
        self.job_dir.mkdir(parents=True)
        self.started = []
        self.status = "processing"

    def start(self, capture_manager, capture_id, pipeline_id, profile_id=None, parameters=None):
        self.started.append({"capture_id": capture_id, "pipeline_id": pipeline_id,
                             "profile_id": profile_id, "parameters": parameters})
        return {"id": "fedcba654321", "status": "queued"}

    def get(self, job_id):
        return {"id": job_id, "status": self.status}


def _mission(tmp_path):
    save_equipment_profile(tmp_path, {
        "antenna_bands_hz": [{"min": 137000000, "max": 138000000}],
        "receiver_bands_hz": [{"min": 137000000, "max": 138000000}],
        "modulations": ["APT"], "polarizations": ["RHCP"], "enabled": True,
    })
    now = datetime.now(timezone.utc)
    item = create_observation(tmp_path, {
        "satellite_name": "NOAA 19", "satellite_norad_id": "33591",
        "scheduled_start": (now - timedelta(seconds=10)).isoformat(),
        "scheduled_end": (now + timedelta(minutes=5)).isoformat(),
    })
    return item, now


def test_decoder_profile_resolution_is_explicit():
    assert resolve_decoder_profile("NOAA 19", "33591", {"modulation": "APT"}) == (
        "noaa_apt", {"satellite_number": "19"})
    assert resolve_decoder_profile("Meteor-M N2", "40069", {"modulation": "LRPT"}) == (
        "meteor_m2_lrpt", {})
    assert resolve_decoder_profile("Unknown satellite", "1", {"modulation": "QPSK"}) == (None, {})


def test_receiver_profile_is_opt_in_and_validated(tmp_path):
    saved = save_receiver_profile(tmp_path, {"enabled": False, "sample_rate": 250000,
        "maximum_duration_seconds": 480, "frequency_correction_ppm": 0})
    assert saved["configured"] is True
    assert saved["enabled"] is False
    import pytest
    from orbit.autonomy import AutonomyError
    with pytest.raises(AutonomyError):
        save_receiver_profile(tmp_path, {"enabled": True, "sample_rate": 12345})


def test_receiver_refuses_to_substitute_simulated_hardware(tmp_path, monkeypatch):
    from orbit import receiver

    mission, now = _mission(tmp_path)
    save_receiver_profile(tmp_path, {"enabled": True})
    capture = FakeCaptureManager()
    decoder = FakeSatDumpManager(tmp_path)
    monkeypatch.setattr(receiver, "discover_devices", lambda: {
        "devices": [], "tools": {"rtl_sdr": False}, "warnings": ["No radio detected"]})
    manager = ReceiverAutomation(tmp_path, capture, decoder)
    result = manager.tick(mission, {"frequency_hz": 137500000, "modulation": "APT"},
        "NOAA 19", datetime.fromisoformat(mission["scheduled_end"]), now)
    assert result["state"] == "hardware_unavailable"
    assert capture.started == []
    assert decoder.started == []


def test_receiver_captures_and_starts_supported_decoder_once(tmp_path, monkeypatch):
    from orbit import receiver

    mission, now = _mission(tmp_path)
    save_receiver_profile(tmp_path, {"enabled": True, "sample_rate": 250000,
        "maximum_duration_seconds": 480})
    capture = FakeCaptureManager()
    decoder = FakeSatDumpManager(tmp_path)
    monkeypatch.setattr(receiver, "discover_devices", lambda: {
        "devices": [{"backend": "rtl_sdr"}], "tools": {"rtl_sdr": True}, "warnings": []})
    manager = ReceiverAutomation(tmp_path, capture, decoder)
    signal = {"frequency_hz": 137500000, "modulation": "APT", "source": "test"}
    pass_end = datetime.fromisoformat(mission["scheduled_end"])
    started = manager.tick(mission, signal, "NOAA 19", pass_end, now)
    assert started["state"] == "capturing"
    assert capture.started[0]["backend"] == "rtl_sdr"
    assert capture.started[0]["frequency_hz"] == 137500000
    assert started["nominal_frequency_hz"] == 137500000
    assert started["doppler_offset_hz"] == 0.0
    assert capture.started[0]["duration_seconds"] <= 480
    decoding = manager.tick(mission, signal, "NOAA 19", pass_end, now)
    assert decoding["state"] == "decoding"
    assert decoder.started[0]["profile_id"] == "noaa_apt"
    assert decoder.started[0]["parameters"]["satellite_number"] == "19"
    decoder.status = "completed"
    decoded = manager.tick(mission, signal, "NOAA 19", pass_end, now)
    assert decoded["state"] == "decoded"
    manager.tick(mission, signal, "NOAA 19", pass_end, now)
    assert len(capture.started) == 1
    assert len(decoder.started) == 1
    linked = list_observation_assets(tmp_path, mission["id"])
    assert any(item["asset_type"] == "capture" for item in linked)
    assert any(item["asset_type"] == "satdump_job" for item in linked)



def test_disabling_receiver_profile_stops_an_active_capture(tmp_path, monkeypatch):
    from orbit import receiver

    mission, now = _mission(tmp_path)
    save_receiver_profile(tmp_path, {"enabled": True})
    capture = FakeCaptureManager()
    decoder = FakeSatDumpManager(tmp_path)
    monkeypatch.setattr(receiver, "discover_devices", lambda: {
        "devices": [{"backend": "rtl_sdr"}], "tools": {"rtl_sdr": True}, "warnings": []})
    manager = ReceiverAutomation(tmp_path, capture, decoder)
    signal = {"frequency_hz": 137500000, "modulation": "APT"}
    pass_end = datetime.fromisoformat(mission["scheduled_end"])
    assert manager.tick(mission, signal, "NOAA 19", pass_end, now)["state"] == "capturing"
    save_receiver_profile(tmp_path, {"enabled": False})
    result = manager.tick(mission, signal, "NOAA 19", pass_end, now)
    assert result["state"] == "stopped"
    assert "disabled" in result["message"]


def test_receiver_automatically_runs_a_multi_segment_pass_and_decode_queue(tmp_path, monkeypatch):
    from orbit import receiver
    from orbit.segment_store import SegmentLedger

    mission, now = _mission(tmp_path)
    mission["scheduled_end"] = (now + timedelta(seconds=1000)).isoformat()
    save_receiver_profile(tmp_path, {"enabled": True, "sample_rate": 250000,
        "maximum_duration_seconds": 480})

    class MultiCaptureManager:
        def __init__(self):
            self.jobs = {}
            self.started = []

        def start(self, payload):
            capture_id = f"{len(self.started) + 1:012x}"
            job = {"id": capture_id, "status": "capturing",
                   "started_at": now.isoformat(), "backend": "rtl_sdr",
                   "file": f"capture-{capture_id}.cu8", **payload}
            self.started.append(job)
            self.jobs[capture_id] = job
            return job

        def get(self, capture_id):
            job = dict(self.jobs[capture_id])
            started_at = datetime.fromisoformat(job["started_at"])
            job.update({"status": "completed",
                        "completed_at": (started_at + timedelta(seconds=job["duration_seconds"])).isoformat(),
                        "actual_bytes": 1000000})
            return job

        def stop(self, capture_id):
            self.jobs[capture_id]["status"] = "stopped"

    class QueueSatDumpManager(FakeSatDumpManager):
        def __init__(self, data_dir):
            super().__init__(data_dir)
            self.started = []
            self.status = "completed"
            self.next_id = 0

        def start(self, capture_manager, capture_id, pipeline_id, profile_id=None, parameters=None):
            self.next_id += 1
            job_id = f"{self.next_id:012x}"
            self.started.append({"capture_id": capture_id, "pipeline_id": pipeline_id,
                                 "profile_id": profile_id, "parameters": parameters})
            return {"id": job_id, "status": "queued"}

        def get(self, job_id):
            return {"id": job_id, "status": self.status}

    monkeypatch.setattr(receiver, "discover_devices", lambda: {
        "devices": [{"backend": "rtl_sdr"}], "tools": {"rtl_sdr": True}, "warnings": []})
    capture = MultiCaptureManager()
    decoder = QueueSatDumpManager(tmp_path)
    manager = ReceiverAutomation(tmp_path, capture, decoder)
    signal = {"frequency_hz": 137500000, "modulation": "APT"}
    pass_end = datetime.fromisoformat(mission["scheduled_end"])

    assert manager.tick(mission, signal, "NOAA 19", pass_end, now)["state"] == "capturing"
    manager.tick(mission, signal, "NOAA 19", pass_end, now)
    manager.tick(mission, signal, "NOAA 19", pass_end, now)
    completed_capture = manager.tick(mission, signal, "NOAA 19", pass_end, now)
    assert completed_capture["capture_state"] == "complete"
    assert len(capture.started) == 3

    for _ in range(6):
        manager.tick(mission, signal, "NOAA 19", pass_end, now)

    manifest = SegmentLedger(tmp_path).get(mission["id"])
    assert [item["status"] for item in manifest["segments"]] == ["captured"] * 3
    assert [item["status"] for item in manifest["decoder_queue"]] == ["completed"] * 3
    assert len(decoder.started) == 3
    assert len([item for item in list_observation_assets(tmp_path, mission["id"])
                if item["asset_type"] == "capture"]) == 3


def test_satdump_manager_marks_persisted_inflight_jobs_interrupted_on_restart(tmp_path):
    import json
    from orbit.satdump import SatDumpManager

    job_dir = tmp_path / "satdump"
    job_dir.mkdir()
    job = {"id": "abcdef123456", "status": "processing", "created_at": "2026-12-14T10:00:00+00:00"}
    (job_dir / "job-abcdef123456.json").write_text(json.dumps(job), encoding="utf-8")

    manager = SatDumpManager(tmp_path)
    recovered = manager.get("abcdef123456")
    assert recovered["status"] == "interrupted"
    assert "Server restarted" in recovered["error"]
    assert not any(item["status"] in {"queued", "processing"} for item in manager.list())
