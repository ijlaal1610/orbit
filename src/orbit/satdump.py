"""Safe, receive-only integration with the SatDump command-line processor."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orbit.sdr import CaptureManager, SDRException

PIPELINE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")
PROCESS_TIMEOUT_SECONDS = 1800


class SatDumpException(ValueError):
    """A safe, user-correctable SatDump integration error."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()



SATDUMP_PROFILES: tuple[dict[str, Any], ...] = (
    {
        "id": "noaa_apt",
        "name": "NOAA APT",
        "pipeline_id": "noaa_apt",
        "satellite_family": "NOAA POES (legacy recordings)",
        "signal_type": "Analog weather-image transmission",
        "band": "VHF weather-satellite allocation around 137 MHz",
        "frequency_guidance": "No fixed frequency is prescribed here. Confirm the satellite's current operational status and published downlink before tuning; this profile is also useful for archived recordings.",
        "sample_rate_guidance": "No universal sample rate is asserted. Match the recording to the signal bandwidth and the installed SatDump pipeline requirements.",
        "input_format": "cu8",
        "required_parameters": [],
        "optional_parameters": ["satellite_number", "start_timestamp", "align_timestamps", "sdrpp_noise_reduction", "save_unsynced"],
        "notes": "SatDump documents satellite_number values 15, 18, and 19 for APT projection/overlay metadata. This ORBIT profile currently records the pipeline choice; pipeline-specific parameter entry is a later step.",
        "availability": "Legacy service; verify that a target satellite is still transmitting before planning a live reception.",
        "docs_url": "https://docs.satdump.org/md_docs_2pages_2Pipelines.html",
    },
    {
        "id": "meteor_m2_lrpt",
        "name": "Meteor-M2 LRPT 72k",
        "pipeline_id": "meteor_m2_lrpt",
        "satellite_family": "Meteor-M",
        "signal_type": "Digital low-rate picture transmission",
        "band": "VHF weather-satellite allocation around 137 MHz",
        "frequency_guidance": "Confirm the specific spacecraft's current published downlink and operating status. Do not treat this band label as a tuning frequency.",
        "sample_rate_guidance": "No universal sample rate is asserted. Match the recording to the signal bandwidth and the installed SatDump pipeline requirements.",
        "input_format": "cu8",
        "required_parameters": [],
        "optional_parameters": ["satellite_number", "fill_missing", "max_fill_lines"],
        "notes": "SatDump documents optional satellite_number overrides M2, M2-2, M2-3, and M2-4. This ORBIT profile currently records the pipeline choice; pipeline-specific parameter entry is a later step.",
        "availability": "Transmission schedules and spacecraft health can change; verify current activity before planning a live reception.",
        "docs_url": "https://docs.satdump.org/md_docs_2pages_2Pipelines.html",
    },
    {
        "id": "meteor_m2x_lrpt",
        "name": "Meteor-M2-X LRPT 72k",
        "pipeline_id": "meteor_m2-x_lrpt",
        "satellite_family": "Meteor-M2-X",
        "signal_type": "Digital low-rate picture transmission",
        "band": "VHF weather-satellite allocation around 137 MHz",
        "frequency_guidance": "Confirm the specific spacecraft's current published downlink and operating status. Do not treat this band label as a tuning frequency.",
        "sample_rate_guidance": "No universal sample rate is asserted. Match the recording to the signal bandwidth and the installed SatDump pipeline requirements.",
        "input_format": "cu8",
        "required_parameters": [],
        "optional_parameters": ["satellite_number", "fill_missing", "max_fill_lines", "rs_usecheck"],
        "notes": "SatDump documents this 72k pipeline separately from meteor_m2_lrpt. Keep Reed-Solomon checking enabled unless a well-understood decoding issue requires otherwise.",
        "availability": "Transmission schedules and spacecraft health can change; verify current activity before planning a live reception.",
        "docs_url": "https://docs.satdump.org/md_docs_2pages_2Pipelines.html",
    },
    {
        "id": "meteor_m2x_lrpt_80k",
        "name": "Meteor-M2-X LRPT 80k",
        "pipeline_id": "meteor_m2-x_lrpt_80k",
        "satellite_family": "Meteor-M2-X",
        "signal_type": "Digital low-rate picture transmission (80k variant)",
        "band": "VHF weather-satellite allocation around 137 MHz",
        "frequency_guidance": "Confirm the specific spacecraft's current published downlink and operating status. Do not treat this band label as a tuning frequency.",
        "sample_rate_guidance": "No universal sample rate is asserted. Match the recording to the signal bandwidth and the installed SatDump pipeline requirements.",
        "input_format": "cu8",
        "required_parameters": [],
        "optional_parameters": ["satellite_number", "fill_missing", "max_fill_lines"],
        "notes": "Use only when the recording is known to be the 80k variant; do not select it merely because the 72k pipeline fails.",
        "availability": "Transmission schedules and spacecraft health can change; verify current activity before planning a live reception.",
        "docs_url": "https://docs.satdump.org/md_docs_2pages_2Pipelines.html",
    },
)


def list_satdump_profiles() -> list[dict[str, Any]]:
    """Return a copy of the curated, documented SatDump profiles."""
    return [dict(profile) for profile in SATDUMP_PROFILES]


def get_satdump_profile(profile_id: str) -> dict[str, Any]:
    for profile in SATDUMP_PROFILES:
        if profile["id"] == profile_id:
            return dict(profile)
    raise SatDumpException(f"Unknown SatDump profile: {profile_id}")


class SatDumpManager:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.job_dir = data_dir / "satdump"
        self.job_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def discover(self) -> dict[str, Any]:
        executable = shutil.which("satdump")
        result: dict[str, Any] = {
            "available": bool(executable),
            "executable": executable,
            "version": None,
            "offline_processing": bool(executable),
            "supported_input_format": "cu8",
            "receive_only": True,
            "note": "Offline processing only. Live SDR control is not exposed by this integration.",
        }
        if not executable:
            result["message"] = "SatDump is not installed or is not on PATH."
            return result
        try:
            completed = subprocess.run(
                [executable, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            output = (completed.stdout or completed.stderr).strip()
            result["version"] = output[:200] if output else "Version not reported"
            result["version_exit_code"] = completed.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            result["message"] = f"SatDump was found but version detection failed: {type(exc).__name__}"
        return result

    def start(self, capture_manager: CaptureManager, capture_id: str, pipeline_id: str, profile_id: str | None = None) -> dict[str, Any]:
        pipeline = str(pipeline_id).strip()
        if not PIPELINE_PATTERN.fullmatch(pipeline):
            raise SatDumpException("pipeline_id must contain only lowercase letters, numbers, and underscores")
        profile = get_satdump_profile(profile_id) if profile_id else None
        if profile and profile["pipeline_id"] != pipeline:
            raise SatDumpException("The selected profile does not match the requested pipeline")
        executable = shutil.which("satdump")
        if not executable:
            raise SatDumpException("SatDump executable not found. Install SatDump and ensure it is on PATH.")
        try:
            capture = capture_manager.get(capture_id)
            input_path = capture_manager.file_path(capture_id)
        except KeyError as exc:
            raise SatDumpException("Capture not found") from exc
        except SDRException as exc:
            raise SatDumpException(str(exc)) from exc
        if capture.get("backend") != "rtl_sdr":
            raise SatDumpException("SatDump processing requires a real RTL-SDR capture; simulated I/Q is not RF data.")
        if input_path.suffix.lower() != ".cu8":
            raise SatDumpException("Unsupported capture format. This integration currently accepts .cu8 recordings only.")

        job_id = uuid.uuid4().hex[:12]
        output_dir = self.job_dir / f"job-{job_id}"
        with self._lock:
            if any(item["status"] in {"queued", "processing"} for item in self._jobs.values()):
                raise SatDumpException("Only one SatDump processing job can run at a time")
            output_dir.mkdir(parents=True, exist_ok=False)
            command = [
                executable, "pipeline", pipeline, "baseband", str(input_path), str(output_dir),
                "--samplerate", str(int(capture["sample_rate"])),
                "--baseband_format", "cu8",
            ]
            job = {
                "id": job_id,
                "capture_id": capture_id,
                "pipeline_id": pipeline,
                "profile_id": profile["id"] if profile else None,
                "profile_name": profile["name"] if profile else None,
                "profile_metadata": profile,
                "status": "queued",
                "created_at": _utc_now(),
                "started_at": None,
                "completed_at": None,
                "output_directory": str(output_dir),
                "command": command,
                "return_code": None,
                "error": None,
                "stdout": "",
                "stderr": "",
                "note": "Processing an actual RTL-SDR recording. SatDump pipeline compatibility depends on the selected satellite and signal.",
            }
            self._jobs[job_id] = job
        thread = threading.Thread(target=self._run, args=(job_id,), daemon=True)
        thread.start()
        return self.get(job_id)

    def _run(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job["status"] = "processing"
            job["started_at"] = _utc_now()
            command = list(job["command"])
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=PROCESS_TIMEOUT_SECONDS,
                check=False,
            )
            with self._lock:
                job = self._jobs[job_id]
                job["return_code"] = result.returncode
                job["stdout"] = (result.stdout or "")[-8000:]
                job["stderr"] = (result.stderr or "")[-8000:]
                job["status"] = "completed" if result.returncode == 0 else "failed"
                if result.returncode != 0:
                    job["error"] = "SatDump returned a non-zero exit code. Check stderr for pipeline or input compatibility."
        except subprocess.TimeoutExpired:
            with self._lock:
                job = self._jobs[job_id]
                job["status"] = "failed"
                job["error"] = "SatDump processing exceeded the 30-minute limit."
        except OSError as exc:
            with self._lock:
                job = self._jobs[job_id]
                job["status"] = "failed"
                job["error"] = f"Could not start SatDump: {type(exc).__name__}: {exc}"
        finally:
            with self._lock:
                job = self._jobs[job_id]
                job["completed_at"] = _utc_now()
                self._save(job)

    def _save(self, job: dict[str, Any]) -> None:
        path = self.job_dir / f"job-{job['id']}.json"
        path.write_text(json.dumps(job, indent=2), encoding="utf-8")

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id in self._jobs:
                return dict(self._jobs[job_id])
        path = self.job_dir / f"job-{job_id}.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        raise KeyError(job_id)

    def list(self) -> list[dict[str, Any]]:
        records: dict[str, dict[str, Any]] = {}
        for path in self.job_dir.glob("job-*.json"):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                records[item["id"]] = item
            except (OSError, json.JSONDecodeError, KeyError):
                continue
        with self._lock:
            records.update({key: dict(value) for key, value in self._jobs.items()})
        return sorted(records.values(), key=lambda item: item.get("created_at", ""), reverse=True)[:100]
