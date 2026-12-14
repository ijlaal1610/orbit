# ORBIT — Autonomous Ground Station

**An open-source, modular platform for satellite tracking, observation planning, and future antenna automation.**

ORBIT is a staged engineering project that starts as a software-only satellite tracking workstation and can grow into a physical ground station. It is designed to reuse existing computers and antennas where practical, keep hardware optional, and make every capability explicit about its data source and limitations.

> **Current status: Phase 3 (receive-only foundation).** ORBIT includes public orbital catalogue ingestion, Skyfield pass prediction, a 3D Earth dashboard, a local SQLite observatory log, SDR device/tool discovery, bounded RTL-SDR IQ capture, a synthetic signal simulator, and FFT spectrum/waterfall analysis. SatDump offline processing for real RTL-SDR recordings is integrated, with initial NOAA APT and Meteor-M LRPT decoder profiles and validated profile-specific options. SatDump product discovery, safe image previews, and capture/job provenance are implemented. A software-only mount simulator, live satellite tracking, receive-capability profiles, signal metadata registry, and compatibility-aware mission planning/scheduling are implemented. Physical motor control is not implemented.

## Project goals

- Track satellites from public orbital element data.
- Visualise current satellite positions on an interactive 3D Earth.
- Search satellite records by name, NORAD catalogue number, or international designator.
- Predict visible passes for a configured ground station.
- Schedule observation sessions and maintain a searchable local history.
- Record observation status, notes, actual times, and orbital-data provenance.
- Export the observatory log as CSV or JSON.
- Keep orbital calculations, UI, storage, and hardware drivers modular.
- Capture raw receive-only SDR samples and retain recording metadata.
- Add payload-specific decoding workflows as optional integrations.
- Add a simulated hardware interface before connecting real motors.
- Make safety interlocks mandatory before autonomous movement.

## What ORBIT is not

- It is not a satellite uplink or transmitter.
- It does not provide internet-independent nationwide communication.
- It cannot receive every satellite with one dish or one feed.
- A DTH dish is only a reflector/platform; its LNB is not a universal satellite receiver.
- A pass prediction does not guarantee reception, visibility through obstructions, or successful decoding.

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| 0 | Requirements, architecture, safety model | Foundation |
| 1 | Local catalogue, pass prediction, API, dashboard | Complete foundation |
| 1.1 | Search, current positions, interactive 3D globe | Implemented; validation ongoing |
| 2 | SQLite observation planner, session history, notes, CSV/JSON export | Implemented; reviewed pass-to-session scheduling available |
| 3 | SDR discovery, bounded RTL-SDR IQ capture, synthetic simulator, capture history | Receive-only foundation and initial offline decoder profiles implemented |
| 3 | SatDump decoder profiles and offline receive processing | Initial profiles implemented |
| 4 | Hardware abstraction and simulated azimuth/elevation mount | Planned |
| 5 | Physical mount, encoders, limit switches, emergency stop | Planned |
| 6 | Autonomous scheduling, fault handling, long-term observatory | Planned |

See [docs/ROADMAP.md](docs/ROADMAP.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and [docs/SAFETY.md](docs/SAFETY.md).

## Quick start

Requirements: Python 3.10 or newer.

```bash
git clone https://github.com/ijlaal1610/orbit.git
cd orbit
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
uvicorn orbit.api:app --reload
```

Open http://127.0.0.1:8000. The interactive dashboard uses CesiumJS and OpenStreetMap tiles, so the browser needs internet access for the 3D globe and map imagery. The local API and cached orbital calculations remain available separately.

The API starts without a configured station. To calculate passes, edit `.env` and set a station latitude, longitude, and elevation. Use coordinates for the actual installation site; do not copy a guessed location. Current global satellite positions do not require a configured observer location.

## Main API endpoints

- `GET /api/health` — service status and configuration state.
- `GET /api/station` — configured station metadata.
- `GET /api/satellites?q=ISS&limit=100` — search catalogue by name, NORAD ID, or international designator.
- `GET /api/positions?limit=150` — calculate current sub-satellite points from cached OMM records.
- `POST /api/catalogue/refresh` — retrieve a public CelesTrak catalogue.
- `GET /api/passes?norad_id=25544&hours=24` — predict passes for a satellite.
- `GET /api/observations?status=planned&limit=200` — list observation sessions.
- `GET /api/observations/intelligence?limit=100` — mission counts, next scheduled session, linked-asset totals, and a derived-state timeline (including overdue planned sessions).
- `GET /api/observation-assets` — list recordings and decoder products linked to sessions.
- `GET /api/observations/{id}/assets` — list assets attached to one session.
- `POST /api/observations/{id}/assets` — attach a completed capture, SatDump job, or individual product.
- `DELETE /api/observations/{id}/assets/{asset_link_id}` — remove an association without deleting the source file.
- `POST /api/observations` — schedule an observation session.
- `PATCH /api/observations/{id}` — update status, notes, or actual observation times.
- `GET /api/observations/export?format=csv` — export sessions as CSV (also supports `json`).
- `GET /api/sdr/devices` — discover SDR devices and installed tools.
- `GET /api/sdr/captures` — list saved capture metadata.
- `POST /api/sdr/captures` — start a bounded receive-only IQ capture (simulator or RTL-SDR).
- `GET /api/sdr/captures/{id}` — inspect capture status.
- `POST /api/sdr/captures/{id}/stop` — stop an active capture.
- `GET /api/sdr/captures/{id}/spectrum` — calculate FFT spectrum and waterfall bins from a recording.
- `GET /api/sdr/captures/{id}/download` — download raw IQ bytes.
- `GET /api/satdump` — check SatDump availability and version.
- `GET /api/satdump/profiles` — list curated decoder profiles and supported options.
- `POST /api/satdump/jobs` — process a real RTL-SDR recording with a selected profile and optional validated parameters.
- `GET /api/satdump/jobs` and `GET /api/satdump/jobs/{id}` — inspect decoder jobs.
- `GET /api/satdump/jobs/{id}/products` — list supported image and metadata products.
- `GET /api/satdump/jobs/{id}/products/{path}` — preview a safe image product from that job.
- `GET /api/docs` — interactive OpenAPI documentation.

Observation times must include a timezone; the dashboard converts browser-local times to UTC before saving. Session data is stored in `ORBIT_DATA_DIR/observations.sqlite3` (default: `./data/observations.sqlite3`). It is not uploaded to a cloud service.

The background service refreshes the default CelesTrak active-satellite catalogue when it is six hours old, and pauses autonomous scheduling if the cache is older than 24 hours. Catalogue refresh uses public CelesTrak data and requires an internet connection. Once orbital elements are cached locally, position and pass calculations can run offline until the data becomes stale. Orbital elements age; always check their epoch and refresh when possible. Current positions are calculated snapshots, not continuous live telemetry.

A static project demo is prepared in `docs/` for GitHub Pages; it is not a live backend. The local ORBIT dashboard and API still require a running Python host.

See [docs/SDR_SETUP.md](docs/SDR_SETUP.md) for receiver installation, capture format, and SatDump offline processing.

## GitHub Pages demo

The static interactive demo is built from `docs/` and is separate from the local FastAPI application. The Pages deployment workflow is ready, but publishing still requires enabling **GitHub Actions** as the Pages source in repository settings. To enable publishing, open **Settings → Pages** for this repository and set **Build and deployment → Source** to **GitHub Actions**. The `Deploy ORBIT demo to GitHub Pages` workflow then publishes `docs/index.html` on updates to `main`. The demo does not provide live satellite data, SDR access, or SatDump execution.

## Configuration

See [.env.example](.env.example). ORBIT deliberately does not guess the station location. Set:

- `ORBIT_STATION_NAME`
- `ORBIT_LATITUDE`
- `ORBIT_LONGITUDE`
- `ORBIT_ELEVATION_M`
- `ORBIT_DATA_DIR` (optional; defaults to `./data`)

## Development

```bash
pip install -e ".[dev]"
pytest
```

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## Software-only mount simulator

The motorised development path includes a software-only azimuth/elevation simulator and live satellite pass tracking from cached orbital elements. It models shortest-path azimuth slews, independent axis rates, configurable elevation soft limits, live position estimates, a normal stop, and a latched emergency stop. It does not connect to GPIO, serial, USB, motor drivers, or a physical antenna mount.

Optional settings: `ORBIT_MOUNT_ELEVATION_MIN_DEG` (default `0`), `ORBIT_MOUNT_ELEVATION_MAX_DEG` (default `90`), `ORBIT_MOUNT_AZIMUTH_RATE_DPS` (default `5`), and `ORBIT_MOUNT_ELEVATION_RATE_DPS` (default `3`). Azimuth is modelled as a full 0–360° wrap axis. These are simulation settings, not certified physical travel limits.

Enter a NORAD ID in the mount panel to track a satellite currently above the local horizon. ORBIT recalculates its topocentric azimuth/elevation on each dashboard poll and updates the simulated mount target. Tracking stops safely if the satellite drops below the horizon, exceeds configured elevation limits, or the operator stops it. This is a software simulation and does not drive physical hardware.

API: `POST /api/mount/track`, `GET /api/mount/tracking`, `POST /api/mount/tracking/stop`, `GET /api/mount/status`, `POST /api/mount/move`, `POST /api/mount/stop`, `POST /api/mount/emergency-stop`, and `POST /api/mount/reset`.

## Legal and safety

Use only receive-only workflows unless you have verified the applicable authorizations and operating conditions. Radio transmission, satellite uplinks, frequency use, and amateur-radio operation are regulated and depend on the service and equipment. See [docs/SAFETY.md](docs/SAFETY.md).

Autonomous movement must not be enabled on a physical mount until hard travel limits, an accessible emergency stop, safe cable routing, weather protection, and a tested manual recovery procedure are installed.

## License

ORBIT is released under the MIT License. See [LICENSE](LICENSE).


## Autonomous mission planning (software-first)

ORBIT does not infer radio frequencies or decoding protocols from TLE/OMM orbital elements. Configure the station antenna and receiver frequency ranges, explicitly supported modulation and polarization in the autonomy equipment profile. Every signal entry must include a verification source, then maintain verified satellite channel information in the signal catalogue. ORBIT also imports active, confirmed downlink records from the public SatNOGS DB; this community-maintained dataset is attributed and retained under its CC BY-SA 4.0 terms. Community records can be incomplete or incorrect, so frequency and mode compatibility is a planning filter, not a guarantee of reception. Only passes whose signal metadata matches both the antenna and receiver are eligible. Missing or incompatible signal metadata means the satellite is rejected, not guessed.

Set enabled=true in the equipment profile to allow the autonomous scheduling endpoint to create future observation sessions. An opt-in background scheduler checks every 15 minutes, refreshes the active CelesTrak catalogue every six hours, evaluates the next 48 hours, and schedules compatible passes with duplicate prevention. When a scheduled compatible pass enters its window, a separate controller automatically starts and updates simulated azimuth/elevation tracking every second. Manual controls and emergency stop take priority. The separate opt-in receiver controller now starts real RTL-SDR captures and supported SatDump jobs when compatible hardware is detected. The mount is still simulated; no physical motors are controlled. All operations remain receive-only.


### Autonomous receiver orchestration

The autonomous receiver has a separate opt-in profile. When enabled, ORBIT requires a detected RTL-SDR device and the real `rtl_sdr` executable. It estimates the instantaneous Doppler shift from orbital range rate at acquisition and tunes to the corrected compatible downlink frequency. This is a start-of-capture correction; continuous retuning during a long pass is still future work. It records a bounded real `.cu8` capture, associates the capture with its scheduled observation, and launches a curated SatDump profile only for explicitly supported APT/LRPT signals. NOAA APT profiles receive the known NOAA spacecraft number when the NORAD ID maps unambiguously. Completed decoder jobs and supported products are linked to the same observation.

Capture size remains capped at 256 MiB per recording; duration is shortened to satisfy that cap. This initial implementation records one bounded segment per pass. A truncated segment is labelled and must not be treated as a complete pass recording. Only RTL-SDR is supported for autonomous capture at this stage; SoapySDR devices are discoverable but not yet controlled by the automatic receiver. The feature is disabled by default and has no simulated-radio fallback. The software mount remains a simulator.
