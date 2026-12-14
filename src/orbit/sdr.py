"""Receive-only SDR discovery and bounded IQ capture management.

The RTL-SDR backend invokes rtl_sdr without a shell. The simulator produces
synthetic bytes only and must never be mistaken for a radio recording.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

MIN_FREQUENCY_HZ = 1_000_000
MAX_FREQUENCY_HZ = 6_000_000_000
MIN_SAMPLE_RATE = 250_000
MAX_SAMPLE_RATE = 2_400_000
MAX_DURATION_SECONDS = 900
MAX_CAPTURE_BYTES = 256 * 1024 * 1024


class SDRException(ValueError):
    """A safe, user-correctable SDR operation error."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_config(payload: dict[str, Any]) -> dict[str, Any]:
    backend = str(payload.get("backend", "simulated"))
    if backend not in {"simulated", "rtl_sdr"}:
        raise SDRException("backend must be 'simulated' or 'rtl_sdr'")
    try:
        frequency = int(payload.get("frequency_hz", 145_800_000))
        sample_rate = int(payload.get("sample_rate", 1_024_000))
        duration = float(payload.get("duration_seconds", 5))
    except (TypeError, ValueError) as exc:
        raise SDRException("Frequency, sample rate, and duration must be numeric") from exc
    if not MIN_FREQUENCY_HZ <= frequency <= MAX_FREQUENCY_HZ:
        raise SDRException("frequency_hz must be between 1 MHz and 6 GHz")
    if not MIN_SAMPLE_RATE <= sample_rate <= MAX_SAMPLE_RATE:
        raise SDRException("sample_rate must be between 250 kS/s and 2.4 MS/s")
    if not 1 <= duration <= MAX_DURATION_SECONDS:
        raise SDRException("duration_seconds must be between 1 and 60 seconds")
    estimated_bytes = int(sample_rate * duration * 2)
    if estimated_bytes > MAX_CAPTURE_BYTES:
        raise SDRException("Capture exceeds the 256 MiB safety limit; reduce rate or duration")
    ppm = payload.get("frequency_correction_ppm", 0)
    if isinstance(ppm, bool) or not isinstance(ppm, int) or not -100 <= ppm <= 100:
        raise SDRException("frequency_correction_ppm must be an integer between -100 and 100")
    gain = payload.get("gain_db")
    if gain is not None:
        try:
            gain = float(gain)
        except (TypeError, ValueError) as exc:
            raise SDRException("gain_db must be numeric or null") from exc
        if not 0 <= gain <= 50:
            raise SDRException("gain_db must be between 0 and 50 dB")
    return {
        "backend": backend,
        "frequency_hz": frequency,
        "sample_rate": sample_rate,
        "duration_seconds": duration,
        "gain_db": gain,
        "frequency_correction_ppm": ppm,
        "estimated_bytes": estimated_bytes,
    }


def discover_devices() -> dict[str, Any]:
    devices: list[dict[str, Any]] = []
    warnings: list[str] = []
    try:
        from SoapySDR import Device  # type: ignore[import-not-found]

        for index, device in enumerate(Device.enumerate()):
            devices.append({
                "id": f"soapy-{index}",
                "driver": str(device.get("driver", "unknown")),
                "label": str(device.get("label", device.get("driver", "SDR device"))),
                "serial": str(device.get("serial", "")) or None,
                "backend": "soapy",
            })
    except ImportError:
        warnings.append("SoapySDR Python bindings are not installed; generic Soapy devices cannot be enumerated.")
    except Exception as exc:  # hardware libraries can fail at runtime
        warnings.append(f"SoapySDR discovery failed: {type(exc).__name__}: {exc}")

    rtl_test = shutil.which("rtl_test")
    if rtl_test:
        try:
            result = subprocess.run(
                [rtl_test, "-t"], capture_output=True, text=True, timeout=4, check=False
            )
            output = (result.stdout + "\n" + result.stderr).strip()
            if "Found" in output and "device" in output.lower():
                devices.append({"id": "rtl-sdr-0", "driver": "rtl_test", "label": "RTL-SDR compatible receiver", "backend": "rtl_sdr"})
            elif "No supported devices found" in output or "No devices found" in output:
                warnings.append("rtl_test is installed, but no RTL-SDR device was detected.")
            elif output:
                warnings.append(output[-500:])
        except subprocess.TimeoutExpired:
            warnings.append("RTL-SDR probe timed out; device presence could not be confirmed.")
        except OSError as exc:
            warnings.append(f"RTL-SDR probe failed: {exc}")
    else:
        warnings.append("rtl_test is not installed; install the rtl-sdr system package to probe RTL-SDR hardware.")

    return {
        "devices": devices,
        "count": len(devices),
        "tools": {
            "rtl_sdr": shutil.which("rtl_sdr") is not None,
            "rtl_test": bool(rtl_test),
            "satdump": shutil.which("satdump") is not None,
        },
        "warnings": warnings,
        "receive_only": True,
    }


class CaptureManager:
    def __init__(self, data_dir: Path):
        self.capture_dir = data_dir / "captures"
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._processes: dict[str, subprocess.Popen] = {}
        self._stop: set[str] = set()

    def start(self, payload: dict[str, Any]) -> dict[str, Any]:
        config = _validate_config(payload)
        if config["backend"] == "rtl_sdr" and not shutil.which("rtl_sdr"):
            raise SDRException("rtl_sdr executable not found. Install the rtl-sdr system package first.")
        capture_id = uuid.uuid4().hex[:12]
        stem = f"capture-{capture_id}"
        iq_path = self.capture_dir / f"{stem}.cu8"
        metadata_path = self.capture_dir / f"{stem}.json"
        job = {
            "id": capture_id,
            **config,
            "status": "queued",
            "created_at": _utc_now(),
            "started_at": None,
            "completed_at": None,
            "file": iq_path.name,
            "metadata_file": metadata_path.name,
            "actual_bytes": 0,
            "error": None,
            "description": "Synthetic narrowband carrier plus noise; not received from an antenna." if config["backend"] == "simulated" else "Raw unsigned 8-bit interleaved I/Q samples from RTL-SDR.",
            "simulator_profile": {"signal": "synthetic_narrowband_carrier", "offset_hz": int(config["sample_rate"] * 0.12), "noise": True} if config["backend"] == "simulated" else None,
        }
        with self._lock:
            if any(item["status"] in {"queued", "capturing"} for item in self._jobs.values()):
                raise SDRException("Only one capture can run at a time")
            self._jobs[capture_id] = job
        thread = threading.Thread(target=self._run, args=(capture_id, iq_path, metadata_path), daemon=True)
        thread.start()
        return self.get(capture_id)

    def _save_metadata(self, capture_id: str, path: Path) -> None:
        with self._lock:
            job = dict(self._jobs[capture_id])
        path.write_text(json.dumps(job, indent=2), encoding="utf-8")

    def _run(self, capture_id: str, iq_path: Path, metadata_path: Path) -> None:
        with self._lock:
            job = self._jobs[capture_id]
            job["status"] = "capturing"
            job["started_at"] = _utc_now()
        self._save_metadata(capture_id, metadata_path)
        try:
            if job["backend"] == "simulated":
                remaining_samples = job["estimated_bytes"] // 2
                sample_index = 0
                rng = np.random.default_rng()
                offset_hz = job["simulator_profile"]["offset_hz"]
                amplitude = 0.34
                with iq_path.open("wb") as output:
                    while remaining_samples > 0:
                        with self._lock:
                            if capture_id in self._stop:
                                break
                        count = min(65_536, remaining_samples)
                        phase = 2 * np.pi * offset_hz * (sample_index + np.arange(count)) / job["sample_rate"]
                        carrier = amplitude * np.exp(1j * phase)
                        noise = rng.normal(0, 0.075, count) + 1j * rng.normal(0, 0.075, count)
                        signal = carrier + noise
                        i_values = np.clip(np.rint(127.5 + 127.5 * signal.real), 0, 255).astype(np.uint8)
                        q_values = np.clip(np.rint(127.5 + 127.5 * signal.imag), 0, 255).astype(np.uint8)
                        interleaved = np.empty(count * 2, dtype=np.uint8)
                        interleaved[0::2] = i_values
                        interleaved[1::2] = q_values
                        output.write(interleaved.tobytes())
                        sample_index += count
                        remaining_samples -= count
                        time.sleep(min(0.05, job["duration_seconds"] / 20))
            else:
                command = [
                    shutil.which("rtl_sdr") or "rtl_sdr",
                    "-f", str(job["frequency_hz"]),
                    "-s", str(job["sample_rate"]),
                    "-n", str(job["estimated_bytes"] // 2),
                ]
                if job["gain_db"] is not None:
                    command.extend(["-g", str(job["gain_db"])])
                if job["frequency_correction_ppm"]:
                    command.extend(["-p", str(job["frequency_correction_ppm"])])
                command.append(str(iq_path))
                process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                with self._lock:
                    self._processes[capture_id] = process
                try:
                    stdout, stderr = process.communicate(timeout=job["duration_seconds"] + 20)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        stdout, stderr = process.communicate(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        stdout, stderr = process.communicate()
                    raise SDRException("RTL-SDR capture timed out and was stopped")
                with self._lock:
                    was_stopped = capture_id in self._stop
                if process.returncode != 0 and not was_stopped:
                    raise SDRException((stderr or stdout or "rtl_sdr capture failed")[-1000:])
            with self._lock:
                job = self._jobs[capture_id]
                job["actual_bytes"] = iq_path.stat().st_size if iq_path.exists() else 0
                job["status"] = "stopped" if capture_id in self._stop else "completed"
                job["completed_at"] = _utc_now()
        except Exception as exc:
            with self._lock:
                job = self._jobs[capture_id]
                job["status"] = "failed"
                job["error"] = str(exc)
                job["completed_at"] = _utc_now()
        finally:
            with self._lock:
                self._processes.pop(capture_id, None)
                self._stop.discard(capture_id)
            self._save_metadata(capture_id, metadata_path)

    def stop(self, capture_id: str) -> dict[str, Any]:
        with self._lock:
            if capture_id not in self._jobs:
                raise KeyError(capture_id)
            job = self._jobs[capture_id]
            if job["status"] not in {"queued", "capturing"}:
                return dict(job)
            self._stop.add(capture_id)
            process = self._processes.get(capture_id)
            if process and process.poll() is None:
                process.terminate()
            return dict(job)

    def get(self, capture_id: str) -> dict[str, Any]:
        with self._lock:
            if capture_id in self._jobs:
                return dict(self._jobs[capture_id])
        metadata_path = self.capture_dir / f"capture-{capture_id}.json"
        if metadata_path.is_file():
            return json.loads(metadata_path.read_text(encoding="utf-8"))
        raise KeyError(capture_id)

    def list(self) -> list[dict[str, Any]]:
        records = []
        for path in self.capture_dir.glob("capture-*.json"):
            try:
                records.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        with self._lock:
            known = {item["id"] for item in records}
            records.extend(dict(item) for key, item in self._jobs.items() if key not in known)
        return sorted(records, key=lambda item: item.get("created_at", ""), reverse=True)[:100]

    def file_path(self, capture_id: str) -> Path:
        record = self.get(capture_id)
        if record["status"] not in {"completed", "stopped"}:
            raise SDRException("Capture file is not ready for download")
        path = (self.capture_dir / record["file"]).resolve()
        if path.parent != self.capture_dir.resolve() or not path.is_file():
            raise SDRException("Capture file is unavailable")
        return path


    def spectrum(self, capture_id: str) -> dict[str, Any]:
        """Return averaged spectrum and waterfall bins from a completed IQ capture."""
        record = self.get(capture_id)
        path = self.file_path(capture_id)
        if record["actual_bytes"] < 8192:
            raise SDRException("Capture is too short for spectrum analysis")
        raw = np.fromfile(path, dtype=np.uint8, count=min(record["actual_bytes"], 2 * 1024 * 1024))
        raw = raw[: len(raw) - (len(raw) % 2)]
        if len(raw) < 8192:
            raise SDRException("Capture does not contain enough I/Q samples")
        iq = ((raw[0::2].astype(np.float32) - 127.5) + 1j * (raw[1::2].astype(np.float32) - 127.5)) / 128.0
        nfft = 4096
        rows = []
        window = np.hanning(nfft).astype(np.float32)
        for start in range(0, min(len(iq) - nfft + 1, nfft * 64), nfft):
            segment = iq[start:start + nfft] * window
            power = np.abs(np.fft.fftshift(np.fft.fft(segment))) ** 2
            db = 10 * np.log10(power / max(float(np.sum(window ** 2)), 1e-12) + 1e-12)
            reduced = db.reshape(256, 16).mean(axis=1)
            rows.append(np.round(reduced, 1).tolist())
        if not rows:
            raise SDRException("No complete FFT frames were available")
        average = np.mean(np.asarray(rows, dtype=np.float32), axis=0)
        offsets = np.fft.fftshift(np.fft.fftfreq(nfft, d=1 / record["sample_rate"]))
        reduced_offsets = offsets.reshape(256, 16).mean(axis=1)
        return {
            "capture_id": capture_id,
            "backend": record["backend"],
            "simulated": record["backend"] == "simulated",
            "centre_frequency_hz": record["frequency_hz"],
            "sample_rate": record["sample_rate"],
            "frequency_offsets_hz": np.round(reduced_offsets, 1).tolist(),
            "spectrum_db": np.round(average, 1).tolist(),
            "waterfall_db": rows[-64:],
            "frames": len(rows),
            "note": "Synthetic signal analysis; not RF evidence." if record["backend"] == "simulated" else "Computed from recorded receiver I/Q samples.",
        }
