# ORBIT Implemented Features — Baseline Inventory

This inventory describes the repository state on `main` at baseline commit `c5d579674e5d7afc08bb7b76369e3cbc29573abd`. It distinguishes software implementation from real-world validation.

## 1. Application foundation — Implemented

- Python package `orbit-ground-station`, version 0.4.0.
- Python 3.10+.
- FastAPI application and Uvicorn server.
- Browser dashboard served from `src/orbit/web/`.
- OpenAPI documentation at `/api/docs`.
- Environment-backed settings and configurable data directory.
- Local-first storage; no remote database configured by default.

## 2. Satellite catalogue and orbital calculations — Implemented

- Public CelesTrak GP/OMM JSON ingestion.
- Local catalogue cache with source and epoch provenance.
- Satellite search by name, NORAD catalogue number and international designator.
- Current sub-satellite position calculations.
- Observer-specific pass predictions using Skyfield.
- Rise, culmination and set information for predicted passes.
- Freshness checks; automatic planning is blocked when orbital data is stale.
- Background refresh policy: default six-hour refresh interval and 24-hour maximum freshness gate.

**Limitations:** predictions depend on orbital element quality and epoch. They are not continuous telemetry or precision manoeuvre-aware ephemerides. Real-world prediction accuracy still needs comparison at the final installation site.

## 3. Dashboard and observation management — Implemented

- Interactive 3D Earth view using CesiumJS.
- Satellite catalogue search and position display.
- Pass prediction and observation planning views.
- SQLite observation history.
- Planned/observing/completed/skipped states and derived missed-state intelligence.
- Notes and actual observation start/end times.
- CSV and JSON export.
- Mission intelligence summary and timeline.
- Observation asset links for captures, SatDump jobs and individual products.
- Asset association can be removed without deleting the source recording/product.

**Limitations:** CesiumJS and map imagery require browser internet access. The static GitHub Pages demo is not the live backend.

## 4. Radio metadata and autonomous planning — Implemented

- Operator-curated signal catalogue.
- Equipment profile for antenna/receiver frequency ranges and supported modulation/polarization.
- Compatibility filtering rejects missing or incompatible signal metadata rather than guessing.
- SatNOGS DB import for active, confirmed downlink records.
- Source IDs, refresh timestamps and CC BY-SA 4.0 attribution retained.
- Operator-maintained signal entries take precedence over imported community records.
- Opportunity ranking and scheduling.
- Duplicate-prevention for generated observation sessions.
- Background autonomy cycle and catalogue freshness gates.
- Autonomous scheduling is opt-in.

**Limitations:** signal metadata can be incomplete or incorrect. Compatibility does not guarantee that the antenna, feed or receiver can actually receive or decode the signal.

## 5. Mount simulation and tracking — Implemented, simulation only

- North-zero, east-positive azimuth/elevation coordinate handling.
- Time-based simulated azimuth/elevation movement.
- Independent axis slew rates.
- Shortest-path azimuth wrap behaviour.
- Configurable elevation soft limits.
- Estimated movement time.
- Normal stop and latched emergency-stop state.
- Explicit emergency-stop reset.
- Satellite topocentric pointing calculation.
- Scheduled-pass tracking controller.
- Manual override and automatic stop conditions.
- Dashboard and API controls.

**Not implemented:** GPIO, serial, USB, network motor driver, physical motor, encoder, home sensor, limit switch or hardwired E-stop. The simulator's limits are not safety-rated.

## 6. SDR and signal analysis — Implemented with boundaries

- Optional SoapySDR device enumeration when bindings are installed.
- RTL-SDR command-line tool discovery and device probe.
- Manual bounded RTL-SDR capture.
- Synthetic capture backend for software-only testing.
- Raw unsigned 8-bit interleaved I/Q (.cu8) storage.
- Capture metadata and status.
- Raw recording download.
- FFT spectrum and waterfall analysis from recordings.
- Capture duration/resource caps.

**Limitations:** SoapySDR enumeration does not mean SoapySDR capture is supported. Synthetic samples are not radio data. The autonomous receiver currently uses RTL-SDR only.

## 7. SatDump integration — Implemented for initial profiles

- SatDump executable/version detection.
- Curated profile catalogue and parameter validation.
- Offline SatDump processing for completed real RTL-SDR recordings.
- Initial NOAA APT and Meteor LRPT/M2-X pipeline selection.
- Profile-specific validated options.
- Job status, command metadata, return code and logs.
- Product discovery for supported image/metadata types.
- Safe image preview and file/path constraints.
- Capture/job/product provenance and observation links.

**Limitations:** a successful SatDump process does not establish scientific validity. Pipeline support is not universal. Hardware-free synthetic captures are rejected for decoder execution.

## 8. Autonomous receiver — Partially implemented

- Separate receiver profile, disabled by default.
- Requires configured station equipment and detected RTL-SDR hardware/tools.
- No simulated-radio fallback.
- Selects a compatible signal and supported decoder profile when available.
- Acquisition-time Doppler correction using orbital range-rate estimate.
- Corrected-frequency compatibility check against configured bands.
- Starts a bounded real RTL-SDR capture.
- Maximum per-file size: 256 MiB.
- One bounded segment per scheduled pass.
- Links capture and SatDump job/product provenance to observation.
- Stops on manual override, emergency stop, profile disable or service shutdown.
- Persisting receiver status and interrupted-job state.

**Not yet full-pass reception:** the recording may be truncated by the size cap; Doppler is not continuously retuned; segmented queue/recovery is not implemented.

## 9. CI and automated tests — Implemented

- GitHub Actions test workflow.
- Python dependency installation and pytest.
- JavaScript syntax check for dashboard application.
- Baseline test result: 84 passed on the recorded CI run.

CI verifies software behaviour in its test environment. It does not verify actual SDR hardware, antenna gain/polarization, motor torque, RF reception, decoded image quality or outdoor safety.

## 10. Deployment status

- Local installation/run instructions exist.
- GitHub Pages static demo workflow exists.
- Pages publishing requires the repository Pages source to be configured for GitHub Actions.
- The static demo is separate from the FastAPI runtime.

Production-grade remote hosting, authentication, monitoring, backup automation and hardware commissioning remain outstanding.
