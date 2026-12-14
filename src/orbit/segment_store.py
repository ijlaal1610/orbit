"""Durable per-observation segment manifests and decoder work queue.

This store records execution state only. It does not launch SDR or SatDump
processes; callers must persist each hardware transition around those actions.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SEGMENT_STATUSES = {"planned", "capturing", "captured", "partial", "failed", "interrupted", "skipped"}
SEGMENT_TRANSITIONS = {
    "planned": {"capturing", "failed", "skipped"},
    "capturing": {"captured", "partial", "failed", "interrupted"},
    "captured": set(),
    "partial": set(),
    "failed": set(),
    "interrupted": set(),
    "skipped": set(),
}
DECODE_STATUSES = {"queued", "processing", "completed", "failed", "interrupted"}
SEGMENT_FIELDS = {
    "status", "capture_id", "nominal_frequency_hz", "corrected_frequency_hz",
    "doppler_offset_hz", "range_rate_km_s", "actual_start_at", "actual_end_at",
    "actual_bytes", "capture_path", "gap_before_seconds", "stop_reason", "error",
    "decoder_status", "satdump_job_id", "products",
}


class SegmentLedgerError(ValueError):
    """Invalid or conflicting segment-ledger operation."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _aware_iso(value: str, field: str) -> str:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise SegmentLedgerError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise SegmentLedgerError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat()


class SegmentLedger:
    """Atomic JSON manifests with idempotent capture/decode work records."""

    def __init__(self, data_dir: Path):
        self.root = Path(data_dir) / "segments"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _path(self, observation_id: int) -> Path:
        if isinstance(observation_id, bool) or not isinstance(observation_id, int) or observation_id <= 0:
            raise SegmentLedgerError("observation_id must be a positive integer")
        return self.root / f"observation-{observation_id}.json"

    def _read(self, observation_id: int) -> dict[str, Any]:
        path = self._path(observation_id)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise KeyError(observation_id) from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise SegmentLedgerError(f"Could not read segment manifest for observation {observation_id}") from exc
        if value.get("manifest_version") != 1 or value.get("observation_id") != observation_id:
            raise SegmentLedgerError("Unsupported or mismatched segment manifest")
        return value

    def _write(self, manifest: dict[str, Any]) -> None:
        path = self._path(manifest["observation_id"])
        temporary = path.with_name(path.name + f".{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
            temporary.replace(path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def create(self, observation_id: int, pass_start: str, pass_end: str,
               segments: list[dict[str, Any]], metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        """Create once; repeat calls for the same pass return its existing manifest."""
        path = self._path(observation_id)
        start, end = _aware_iso(pass_start, "pass_start"), _aware_iso(pass_end, "pass_end")
        if end <= start:
            raise SegmentLedgerError("pass_end must be later than pass_start")
        with self._lock:
            if path.exists():
                existing = self._read(observation_id)
                if existing["pass_start"] != start or existing["pass_end"] != end:
                    raise SegmentLedgerError("observation already has a manifest for a different pass window")
                return existing
        if not isinstance(segments, list) or not segments:
            raise SegmentLedgerError("segments must be a non-empty list")
        prepared = []
        for expected_index, item in enumerate(segments):
            if not isinstance(item, dict) or item.get("index") != expected_index:
                raise SegmentLedgerError("segments must be dictionaries with consecutive zero-based indexes")
            seg_start = _aware_iso(item.get("start_at"), "segment start_at")
            seg_end = _aware_iso(item.get("end_at"), "segment end_at")
            if seg_end <= seg_start:
                raise SegmentLedgerError("segment end_at must be later than start_at")
            if expected_index == 0 and seg_start != start:
                raise SegmentLedgerError("first segment must start at pass_start")
            if expected_index and seg_start != prepared[-1]["end_at"]:
                raise SegmentLedgerError("segment windows must be contiguous and ordered")
            if seg_end > end:
                raise SegmentLedgerError("segment cannot end after pass_end")
            prepared.append({
                **item, "index": expected_index, "start_at": seg_start, "end_at": seg_end,
                "status": "planned", "decoder_status": "not_queued",
            })
        if prepared[-1]["end_at"] != end:
            raise SegmentLedgerError("last segment must end at pass_end")
        try:
            json.dumps(metadata or {})
        except (TypeError, ValueError) as exc:
            raise SegmentLedgerError("metadata must be JSON serializable") from exc
        with self._lock:
            manifest = {
                "manifest_version": 1, "observation_id": observation_id,
                "pass_start": start, "pass_end": end, "created_at": _utc_now(),
                "updated_at": _utc_now(), "metadata": metadata or {},
                "segments": prepared, "decoder_queue": [],
            }
            self._write(manifest)
            return manifest

    def get(self, observation_id: int) -> dict[str, Any]:
        with self._lock:
            return self._read(observation_id)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            records = []
            for path in sorted(self.root.glob("observation-*.json")):
                try:
                    observation_id = int(path.stem.removeprefix("observation-"))
                    records.append(self._read(observation_id))
                except (ValueError, SegmentLedgerError, KeyError):
                    continue
            return records

    def update_segment(self, observation_id: int, segment_index: int,
                       updates: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(updates, dict) or not updates:
            raise SegmentLedgerError("updates must be a non-empty object")
        unknown = set(updates) - SEGMENT_FIELDS
        if unknown:
            raise SegmentLedgerError("Unsupported segment field(s): " + ", ".join(sorted(unknown)))
        with self._lock:
            manifest = self._read(observation_id)
            if isinstance(segment_index, bool) or not isinstance(segment_index, int) or not 0 <= segment_index < len(manifest["segments"]):
                raise SegmentLedgerError("segment_index does not exist")
            segment = manifest["segments"][segment_index]
            if "status" in updates:
                new_status = updates["status"]
                if new_status not in SEGMENT_STATUSES:
                    raise SegmentLedgerError("Invalid segment status")
                if new_status != segment["status"] and new_status not in SEGMENT_TRANSITIONS[segment["status"]]:
                    raise SegmentLedgerError(f"Invalid segment transition: {segment['status']} -> {new_status}")
            for field in ("actual_start_at", "actual_end_at"):
                if field in updates and updates[field] is not None:
                    updates = dict(updates)
                    updates[field] = _aware_iso(updates[field], field)
            if "actual_bytes" in updates and (isinstance(updates["actual_bytes"], bool) or not isinstance(updates["actual_bytes"], int) or updates["actual_bytes"] < 0):
                raise SegmentLedgerError("actual_bytes must be a non-negative integer")
            if "products" in updates and not isinstance(updates["products"], list):
                raise SegmentLedgerError("products must be a list")
            segment.update(updates)
            manifest["updated_at"] = _utc_now()
            self._write(manifest)
            return dict(segment)

    def enqueue_decode(self, observation_id: int, segment_index: int, capture_id: str,
                       pipeline_id: str, profile_id: str | None = None,
                       parameters: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(capture_id, str) or len(capture_id) != 12 or any(c not in "0123456789abcdef" for c in capture_id):
            raise SegmentLedgerError("capture_id must be a 12-character hexadecimal ID")
        if not isinstance(pipeline_id, str) or not pipeline_id or len(pipeline_id) > 64:
            raise SegmentLedgerError("pipeline_id is required")
        try:
            json.dumps(parameters or {})
        except (TypeError, ValueError) as exc:
            raise SegmentLedgerError("decoder parameters must be JSON serializable") from exc
        with self._lock:
            manifest = self._read(observation_id)
            if isinstance(segment_index, bool) or not isinstance(segment_index, int) or not 0 <= segment_index < len(manifest["segments"]):
                raise SegmentLedgerError("segment_index does not exist")
            segment = manifest["segments"][segment_index]
            if segment["status"] not in {"captured", "partial"}:
                raise SegmentLedgerError("only captured segments can be queued for decoding")
            for job in manifest["decoder_queue"]:
                if job["capture_id"] == capture_id:
                    return dict(job)
            job = {
                "id": uuid.uuid4().hex[:12], "observation_id": observation_id,
                "segment_index": segment_index, "capture_id": capture_id,
                "pipeline_id": pipeline_id, "profile_id": profile_id,
                "parameters": parameters or {}, "status": "queued",
                "created_at": _utc_now(), "started_at": None, "completed_at": None,
                "attempts": 0, "satdump_job_id": None, "error": None,
            }
            manifest["decoder_queue"].append(job)
            segment["decoder_status"] = "queued"
            manifest["updated_at"] = _utc_now()
            self._write(manifest)
            return dict(job)

    def claim_next_decode(self) -> dict[str, Any] | None:
        """Claim the oldest queued job; only one caller can claim it at a time."""
        with self._lock:
            for path in sorted(self.root.glob("observation-*.json")):
                try:
                    observation_id = int(path.stem.removeprefix("observation-"))
                    manifest = self._read(observation_id)
                except (ValueError, SegmentLedgerError, KeyError):
                    continue
                job = next((item for item in manifest["decoder_queue"] if item["status"] == "queued"), None)
                if job is None:
                    continue
                job["status"] = "processing"
                job["started_at"] = _utc_now()
                job["attempts"] += 1
                manifest["segments"][job["segment_index"]]["decoder_status"] = "processing"
                manifest["updated_at"] = _utc_now()
                self._write(manifest)
                return dict(job)
            return None

    def attach_decode_job(self, observation_id: int, job_id: str, satdump_job_id: str) -> dict[str, Any]:
        """Persist the SatDump job identifier while a queue item is processing."""
        if not isinstance(satdump_job_id, str) or len(satdump_job_id) != 12 or any(
            char not in "0123456789abcdef" for char in satdump_job_id
        ):
            raise SegmentLedgerError("satdump_job_id must be a 12-character hexadecimal ID")
        with self._lock:
            manifest = self._read(observation_id)
            job = next((item for item in manifest["decoder_queue"] if item["id"] == job_id), None)
            if job is None:
                raise KeyError(job_id)
            if job["status"] != "processing":
                raise SegmentLedgerError("only a processing decode job can be attached")
            if job.get("satdump_job_id") not in {None, satdump_job_id}:
                raise SegmentLedgerError("decode job already references a different SatDump job")
            job["satdump_job_id"] = satdump_job_id
            segment = manifest["segments"][job["segment_index"]]
            segment["satdump_job_id"] = satdump_job_id
            manifest["updated_at"] = _utc_now()
            self._write(manifest)
            return dict(job)

    def finish_decode(self, observation_id: int, job_id: str, status: str,
                      error: str | None = None, satdump_job_id: str | None = None) -> dict[str, Any]:
        if status not in {"completed", "failed", "interrupted"}:
            raise SegmentLedgerError("decode status must be completed, failed, or interrupted")
        with self._lock:
            manifest = self._read(observation_id)
            job = next((item for item in manifest["decoder_queue"] if item["id"] == job_id), None)
            if job is None:
                raise KeyError(job_id)
            if job["status"] != "processing":
                raise SegmentLedgerError("only a processing decode job can be finalized")
            job.update({"status": status, "error": error, "satdump_job_id": satdump_job_id,
                        "completed_at": _utc_now()})
            manifest["segments"][job["segment_index"]]["decoder_status"] = status
            if satdump_job_id:
                manifest["segments"][job["segment_index"]]["satdump_job_id"] = satdump_job_id
            manifest["updated_at"] = _utc_now()
            self._write(manifest)
            return dict(job)

    def recover_after_restart(self) -> dict[str, int]:
        """Mark in-flight work interrupted; leave queued jobs available for a worker."""
        counts = {"segments_interrupted": 0, "decodes_interrupted": 0}
        with self._lock:
            for manifest in self.list():
                changed = False
                for segment in manifest["segments"]:
                    if segment["status"] == "capturing":
                        segment["status"] = "interrupted"
                        segment["stop_reason"] = "server_restart"
                        counts["segments_interrupted"] += 1
                        changed = True
                for job in manifest["decoder_queue"]:
                    if job["status"] == "processing":
                        job["status"] = "interrupted"
                        job["error"] = "Server restarted while decoder job was processing; review before retry."
                        job["completed_at"] = _utc_now()
                        manifest["segments"][job["segment_index"]]["decoder_status"] = "interrupted"
                        counts["decodes_interrupted"] += 1
                        changed = True
                if changed:
                    manifest["updated_at"] = _utc_now()
                    self._write(manifest)
        return counts
