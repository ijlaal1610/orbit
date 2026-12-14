from datetime import datetime, timedelta, timezone

import pytest

from orbit.segment_store import SegmentLedger, SegmentLedgerError


def _plan():
    start = datetime(2026, 12, 14, 10, tzinfo=timezone.utc)
    return start, start + timedelta(seconds=10), [
        {"index": 0, "start_at": start.isoformat(),
         "end_at": (start + timedelta(seconds=5)).isoformat(), "duration_seconds": 5},
        {"index": 1, "start_at": (start + timedelta(seconds=5)).isoformat(),
         "end_at": (start + timedelta(seconds=10)).isoformat(), "duration_seconds": 5},
    ]


def _ledger(tmp_path):
    start, end, plan = _plan()
    ledger = SegmentLedger(tmp_path)
    manifest = ledger.create(42, start.isoformat(), end.isoformat(), plan,
                             {"satellite": "NOAA 19"})
    return ledger, manifest


def test_manifest_creation_is_durable_and_idempotent(tmp_path):
    ledger, first = _ledger(tmp_path)
    second = SegmentLedger(tmp_path).create(
        42, first["pass_start"], first["pass_end"],
        [{"index": i, "start_at": s["start_at"], "end_at": s["end_at"]}
         for i, s in enumerate(first["segments"])],
    )
    assert second["observation_id"] == 42
    assert len(second["segments"]) == 2
    assert SegmentLedger(tmp_path).get(42)["metadata"]["satellite"] == "NOAA 19"


def test_manifest_rejects_non_contiguous_or_mismatched_windows(tmp_path):
    start, end, plan = _plan()
    ledger = SegmentLedger(tmp_path)
    broken = [dict(plan[0]), dict(plan[1], start_at=(start + timedelta(seconds=6)).isoformat())]
    with pytest.raises(SegmentLedgerError, match="contiguous"):
        ledger.create(42, start.isoformat(), end.isoformat(), broken)
    ledger.create(42, start.isoformat(), end.isoformat(), plan)
    with pytest.raises(SegmentLedgerError, match="different pass window"):
        ledger.create(42, start.isoformat(), (end + timedelta(seconds=1)).isoformat(), plan)


def test_segment_lifecycle_and_decoder_queue_are_persisted(tmp_path):
    ledger, _ = _ledger(tmp_path)
    ledger.update_segment(42, 0, {"status": "capturing", "actual_start_at": "2026-12-14T10:00:00Z"})
    ledger.update_segment(42, 0, {"status": "captured", "capture_id": "abcdef123456",
                                  "actual_bytes": 1234, "actual_end_at": "2026-12-14T10:00:05Z"})
    queued = ledger.enqueue_decode(42, 0, "abcdef123456", "noaa_apt", "noaa_apt",
                                   {"satellite_number": "19"})
    assert queued["status"] == "queued"
    assert ledger.enqueue_decode(42, 0, "abcdef123456", "noaa_apt")["id"] == queued["id"]
    claimed = SegmentLedger(tmp_path).claim_next_decode()
    assert claimed["id"] == queued["id"]
    assert claimed["attempts"] == 1
    finished = SegmentLedger(tmp_path).finish_decode(42, queued["id"], "completed",
                                                      satdump_job_id="fedcba654321")
    assert finished["status"] == "completed"
    persisted = ledger.get(42)
    assert persisted["segments"][0]["status"] == "captured"
    assert persisted["segments"][0]["decoder_status"] == "completed"
    assert persisted["segments"][0]["satdump_job_id"] == "fedcba654321"


def test_decoder_queue_is_fifo_across_manifests_and_only_claimed_once(tmp_path):
    ledger, _ = _ledger(tmp_path)
    ledger.update_segment(42, 0, {"status": "capturing"})
    ledger.update_segment(42, 0, {"status": "captured", "capture_id": "abcdef123456"})
    ledger.enqueue_decode(42, 0, "abcdef123456", "noaa_apt")
    claimed = ledger.claim_next_decode()
    assert claimed["status"] == "processing"
    assert ledger.claim_next_decode() is None


def test_restart_marks_inflight_work_interrupted_but_preserves_queued(tmp_path):
    ledger, _ = _ledger(tmp_path)
    ledger.update_segment(42, 0, {"status": "capturing"})
    ledger.update_segment(42, 1, {"status": "capturing"})
    ledger.update_segment(42, 1, {"status": "captured", "capture_id": "abcdef123456"})
    queued = ledger.enqueue_decode(42, 1, "abcdef123456", "noaa_apt")
    ledger.claim_next_decode()
    counts = SegmentLedger(tmp_path).recover_after_restart()
    assert counts == {"segments_interrupted": 1, "decodes_interrupted": 1}
    state = ledger.get(42)
    assert state["segments"][0]["status"] == "interrupted"
    assert state["decoder_queue"][0]["status"] == "interrupted"
    assert state["decoder_queue"][0]["id"] == queued["id"]


def test_invalid_transitions_and_unfinished_segments_cannot_be_decoded(tmp_path):
    ledger, _ = _ledger(tmp_path)
    with pytest.raises(SegmentLedgerError, match="Invalid segment transition"):
        ledger.update_segment(42, 0, {"status": "captured"})
    with pytest.raises(SegmentLedgerError, match="only captured"):
        ledger.enqueue_decode(42, 0, "abcdef123456", "noaa_apt")
    with pytest.raises(SegmentLedgerError, match="positive integer"):
        ledger.get(0)



def test_decode_worker_runs_queue_and_persists_satdump_link(tmp_path):
    from orbit.decoder_worker import SatDumpQueueWorker

    ledger, _ = _ledger(tmp_path)
    ledger.update_segment(42, 0, {"status": "capturing"})
    ledger.update_segment(42, 0, {"status": "captured", "capture_id": "abcdef123456"})
    queued = ledger.enqueue_decode(42, 0, "abcdef123456", "noaa_apt", "noaa_apt")

    class Capture:
        def get(self, capture_id):
            return {"id": capture_id, "backend": "rtl_sdr", "sample_rate": 250000}

        def file_path(self, capture_id):
            from pathlib import Path
            return Path("/tmp/fake.cu8")

    class SatDump:
        def __init__(self):
            self.job_dir = tmp_path / "satdump"
            self.job_dir.mkdir()
            self.status = "processing"
            self.started = []

        def start(self, capture_manager, capture_id, pipeline_id, profile_id=None, parameters=None):
            self.started.append((capture_id, pipeline_id, profile_id))
            return {"id": "fedcba654321", "status": "queued"}

        def get(self, job_id):
            return {"id": job_id, "status": self.status}

    satdump = SatDump()
    worker = SatDumpQueueWorker(tmp_path, Capture(), satdump, ledger)
    started = worker.tick()
    assert started["state"] == "processing"
    assert satdump.started == [("abcdef123456", "noaa_apt", "noaa_apt")]
    manifest = ledger.get(42)
    assert manifest["decoder_queue"][0]["satdump_job_id"] == "fedcba654321"
    assert manifest["segments"][0]["satdump_job_id"] == "fedcba654321"

    satdump.status = "completed"
    finished = worker.tick()
    assert finished["state"] == "completed"
    manifest = ledger.get(42)
    assert manifest["decoder_queue"][0]["status"] == "completed"
    assert manifest["segments"][0]["decoder_status"] == "completed"
    assert worker.tick()["state"] == "idle"


def test_decode_worker_does_not_retry_failed_satdump_start(tmp_path):
    from orbit.decoder_worker import SatDumpQueueWorker
    from orbit.satdump import SatDumpException

    ledger, _ = _ledger(tmp_path)
    ledger.update_segment(42, 0, {"status": "capturing"})
    ledger.update_segment(42, 0, {"status": "captured", "capture_id": "abcdef123456"})
    queued = ledger.enqueue_decode(42, 0, "abcdef123456", "noaa_apt")

    class SatDump:
        def start(self, *args, **kwargs):
            raise SatDumpException("SatDump executable missing")

    worker = SatDumpQueueWorker(tmp_path, object(), SatDump(), ledger)
    result = worker.tick()
    assert result["state"] == "failed"
    manifest = ledger.get(42)
    assert manifest["decoder_queue"][0]["id"] == queued["id"]
    assert manifest["decoder_queue"][0]["status"] == "failed"
