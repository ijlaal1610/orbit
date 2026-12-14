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

PIPELINE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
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
        "notes": "SatDump documents satellite_number values 15, 18, and 19 for APT projection/overlay metadata. ORBIT exposes the documented options below and validates them before launch.",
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
        "notes": "SatDump documents optional satellite_number overrides M2, M2-2, M2-3, and M2-4. ORBIT exposes the documented options below and validates them before launch.",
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
        "notes": "Use only when the recording is known to be the 80k variant; do not select it merely because the 72k pipeline fails.",
        "availability": "Transmission schedules and spacecraft health can change; verify current activity before planning a live reception.",
        "docs_url": "https://docs.satdump.org/md_docs_2pages_2Pipelines.html",
    },
)


PROFILE_PARAMETER_SCHEMAS: dict[str, list[dict[str, Any]]] = {
    "noaa_apt": [
        {
            "key": "satellite_number",
            "label": "Satellite number",
            "type": "select",
            "choices": [
                "15",
                "18",
                "19"
            ],
            "help": "Needed for projections and overlays."
        },
        {
            "key": "start_timestamp",
            "label": "Recording start time (UTC Unix seconds)",
            "type": "integer",
            "min": 1,
            "help": "Optional if timestamp metadata is already available."
        },
        {
            "key": "align_timestamps",
            "label": "Align timestamps",
            "type": "boolean",
            "default": True
        },
        {
            "key": "sdrpp_noise_reduction",
            "label": "SDR++ noise reduction",
            "type": "boolean",
            "default": True
        },
        {
            "key": "save_unsynced",
            "label": "Save unsynchronised image",
            "type": "boolean",
            "default": True
        },
        {
            "key": "autocrop_wedges",
            "label": "Auto-crop telemetry wedges",
            "type": "boolean",
            "default": False
        },
        {
            "key": "max_crop_stddev",
            "label": "Maximum crop standard deviation",
            "type": "integer",
            "min": 400,
            "max": 10000,
            "default": 3500
        },
        {
            "key": "save_wav",
            "label": "Save WAV audio",
            "type": "boolean",
            "default": False
        }
    ],
    "meteor_m2_lrpt": [
        {
            "key": "satellite_number",
            "label": "Satellite identifier override",
            "type": "select",
            "choices": [
                "M2",
                "M2-2",
                "M2-3",
                "M2-4"
            ],
            "help": "Optional; leave unset for automatic detection."
        },
        {
            "key": "fill_missing",
            "label": "Fill missing image lines",
            "type": "boolean",
            "default": False
        },
        {
            "key": "max_fill_lines",
            "label": "Maximum contiguous lines to fill",
            "type": "integer",
            "min": 1,
            "max": 500,
            "default": 50
        }
    ],
    "meteor_m2x_lrpt": [
        {
            "key": "satellite_number",
            "label": "Satellite identifier override",
            "type": "select",
            "choices": [
                "M2",
                "M2-2",
                "M2-3",
                "M2-4"
            ],
            "help": "Optional; leave unset for automatic detection."
        },
        {
            "key": "fill_missing",
            "label": "Fill missing image lines",
            "type": "boolean",
            "default": False
        },
        {
            "key": "max_fill_lines",
            "label": "Maximum contiguous lines to fill",
            "type": "integer",
            "min": 1,
            "max": 500,
            "default": 50
        },
        {
            "key": "rs_usecheck",
            "label": "Enforce Reed-Solomon checks",
            "type": "boolean",
            "default": True
        }
    ],
    "meteor_m2x_lrpt_80k": [
        {
            "key": "satellite_number",
            "label": "Satellite identifier override",
            "type": "select",
            "choices": [
                "M2",
                "M2-2",
                "M2-3",
                "M2-4"
            ],
            "help": "Optional; leave unset for automatic detection."
        },
        {
            "key": "fill_missing",
            "label": "Fill missing image lines",
            "type": "boolean",
            "default": False
        },
        {
            "key": "max_fill_lines",
            "label": "Maximum contiguous lines to fill",
            "type": "integer",
            "min": 1,
            "max": 500,
            "default": 50
        }
    ]
}

def list_satdump_profiles() -> list[dict[str, Any]]:
    """Return a copy of the curated, documented SatDump profiles."""
    profiles = []
    for profile in SATDUMP_PROFILES:
        item = dict(profile)
        item["parameter_schema"] = [dict(parameter) for parameter in PROFILE_PARAMETER_SCHEMAS.get(profile["id"], [])]
        profiles.append(item)
    return profiles


def get_satdump_profile(profile_id: str) -> dict[str, Any]:
    for profile in list_satdump_profiles():
        if profile["id"] == profile_id:
            return profile
    raise SatDumpException(f"Unknown SatDump profile: {profile_id}")


def validate_profile_parameters(profile: dict[str, Any], parameters: dict[str, Any] | None) -> dict[str, Any]:
    """Validate only explicitly supported, profile-specific SatDump CLI parameters."""
    if parameters is None:
        supplied: dict[str, Any] = {}
    elif isinstance(parameters, dict):
        supplied = parameters
    else:
        raise SatDumpException("parameters must be a JSON object")
    schema = {item["key"]: item for item in profile.get("parameter_schema", [])}
    unknown = sorted(set(supplied) - set(schema))
    if unknown:
        raise SatDumpException("Unsupported parameter(s) for this profile: " + ", ".join(unknown))
    validated: dict[str, Any] = {}
    for key, value in supplied.items():
        spec = schema[key]
        kind = spec["type"]
        if kind == "boolean":
            if not isinstance(value, bool):
                raise SatDumpException(f"{key} must be true or false")
            validated[key] = value
        elif kind == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise SatDumpException(f"{key} must be an integer")
            if value < spec.get("min", value) or value > spec.get("max", value):
                raise SatDumpException(f"{key} is outside the permitted range")
            validated[key] = value
        elif kind == "select":
            if not isinstance(value, str) or value not in spec.get("choices", []):
                raise SatDumpException(f"{key} must be one of: " + ", ".join(spec.get("choices", [])))
            validated[key] = value
        else:
            raise SatDumpException(f"Unsupported parameter type in profile: {kind}")
    return validated


class SatDumpManager:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.job_dir = data_dir / "satdump"
        self.job_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._recover_interrupted_jobs()

    def _recover_interrupted_jobs(self) -> None:
        """Prevent stale persisted jobs from blocking the queue after a restart."""
        for path in self.job_dir.glob("job-*.json"):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
                if job.get("status") in {"queued", "processing"}:
                    job["status"] = "interrupted"
                    job["error"] = "Server restarted while SatDump was active; inspect the recording before retrying."
                    job["completed_at"] = _utc_now()
                    self._save(job)
                if isinstance(job.get("id"), str):
                    self._jobs[job["id"]] = job
            except (OSError, json.JSONDecodeError, KeyError, TypeError):
                continue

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

    def start(self, capture_manager: CaptureManager, capture_id: str, pipeline_id: str, profile_id: str | None = None, parameters: dict[str, Any] | None = None) -> dict[str, Any]:
        pipeline = str(pipeline_id).strip()
        if not PIPELINE_PATTERN.fullmatch(pipeline):
            raise SatDumpException("pipeline_id must contain lowercase letters, numbers, underscores, or hyphens")
        profile = get_satdump_profile(profile_id) if profile_id else None
        if profile and profile["pipeline_id"] != pipeline:
            raise SatDumpException("The selected profile does not match the requested pipeline")
        if parameters and not profile:
            raise SatDumpException("Select a curated profile before supplying pipeline parameters")
        validated_parameters = validate_profile_parameters(profile, parameters) if profile else {}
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
            command.extend(f"--{key}={value}" for key, value in validated_parameters.items())
            job = {
                "id": job_id,
                "capture_id": capture_id,
                "pipeline_id": pipeline,
                "profile_id": profile["id"] if profile else None,
                "profile_name": profile["name"] if profile else None,
                "profile_metadata": profile,
                "parameters": validated_parameters,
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
