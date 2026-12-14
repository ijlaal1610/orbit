"""Durable, single-worker SatDump queue for captured pass segments."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from orbit.observations import link_observation_asset
from orbit.satdump import SatDumpException
from orbit.satdump_products import list_products
from orbit.segment_store import SegmentLedger, SegmentLedgerError


class SatDumpQueueWorker:
    """Process queued real-RF segments without blocking the capture coordinator.

    A processing item is never automatically reclaimed after restart. The ledger's
    recovery routine marks it interrupted, requiring operator review.
    """

    def __init__(self, data_dir: Path, capture_manager: Any, satdump_manager: Any,
                 ledger: SegmentLedger | None = None):
        self.data_dir = Path(data_dir)
        self.capture_manager = capture_manager
        self.satdump_manager = satdump_manager
        self.ledger = ledger or SegmentLedger(self.data_dir)
        self._lock = threading.RLock()
        self._active: dict[str, Any] | None = None

    def tick(self) -> dict[str, Any]:
        with self._lock:
            if self._active is not None:
                return self._poll_active()
            active_jobs = []
            if hasattr(self.satdump_manager, "list"):
                try:
                    active_jobs = [
                        item for item in self.satdump_manager.list()
                        if item.get("status") in {"queued", "processing"}
                    ]
                except (OSError, ValueError, TypeError):
                    active_jobs = []
            if active_jobs:
                return {"state": "busy", "message": "SatDump is already processing another job; queued segment decoding will wait."}
            queued = self.ledger.claim_next_decode()
            if queued is None:
                return {"state": "idle", "message": "No queued segment decodes."}
            try:
                job = self.satdump_manager.start(
                    self.capture_manager, queued["capture_id"], queued["pipeline_id"],
                    profile_id=queued.get("profile_id"), parameters=queued.get("parameters") or {},
                )
                self.ledger.attach_decode_job(
                    int(queued["observation_id"]), queued["id"], str(job["id"])
                )
                self._active = {**queued, "satdump_job_id": job["id"]}
                try:
                    link_observation_asset(
                        self.data_dir, int(queued["observation_id"]), "satdump_job", job["id"]
                    )
                except (ValueError, KeyError):
                    pass
                return {"state": "processing", "queue_job": queued, "satdump_job": job}
            except (SatDumpException, KeyError, TypeError, ValueError, SegmentLedgerError) as exc:
                self.ledger.finish_decode(
                    int(queued["observation_id"]), queued["id"], "failed", error=str(exc)
                )
                return {"state": "failed", "queue_job_id": queued["id"], "message": str(exc)}

    def _poll_active(self) -> dict[str, Any]:
        queued = self._active
        assert queued is not None
        observation_id = int(queued["observation_id"])
        queue_id = str(queued["id"])
        satdump_id = str(queued["satdump_job_id"])
        try:
            job = self.satdump_manager.get(satdump_id)
        except (KeyError, TypeError) as exc:
            self.ledger.finish_decode(observation_id, queue_id, "interrupted",
                                      error=f"SatDump job unavailable: {exc}",
                                      satdump_job_id=satdump_id)
            self._active = None
            return {"state": "interrupted", "queue_job_id": queue_id, "message": str(exc)}
        if job.get("status") in {"queued", "processing"}:
            return {"state": "processing", "queue_job": queued, "satdump_job": job}

        status = "completed" if job.get("status") == "completed" else "failed"
        products: list[dict[str, Any]] = []
        if status == "completed":
            try:
                products = list_products(self.satdump_manager.job_dir, satdump_id)
                for product in products:
                    link_observation_asset(
                        self.data_dir, observation_id, "product", satdump_id,
                        product["relative_path"],
                    )
            except (ValueError, KeyError, OSError):
                products = []
        self.ledger.finish_decode(
            observation_id, queue_id, status, error=job.get("error"),
            satdump_job_id=satdump_id,
        )
        if products:
            manifest = self.ledger.get(observation_id)
            segment_index = int(queued["segment_index"])
            self.ledger.update_segment(observation_id, segment_index, {"products": products})
        self._active = None
        return {"state": status, "queue_job_id": queue_id, "satdump_job": job,
                "products": products, "message": job.get("error") or
                ("Segment decoding completed." if status == "completed" else "Segment decoding failed.")}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"state": "processing" if self._active else "idle",
                    "active_queue_job": dict(self._active) if self._active else None}
