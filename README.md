# ORBIT — Autonomous Ground Station

**An open-source, modular platform for satellite tracking, observation planning, and future antenna automation.**

ORBIT is a staged engineering project that starts as a software-only satellite tracking workstation and can grow into a physical ground station. It is designed to reuse existing computers and antennas where practical, keep hardware optional, and make every capability explicit about its data source and limitations.

> **Current status: Phase 1.1.** ORBIT now includes public orbital catalogue ingestion, Skyfield pass prediction, a local API, searchable catalogue, current satellite subpoint calculations, and an interactive 3D Earth dashboard. It does not yet control motors or receive satellite signals.

## Project goals

- Track satellites from public orbital element data.
- Visualise current satellite positions on an interactive 3D Earth.
- Search satellite records by name, NORAD catalogue number, or international designator.
- Predict visible passes for a configured ground station.
- Provide a local dashboard and documented API.
- Keep orbital calculations, UI, storage, and hardware drivers modular.
- Add receive-only SDR workflows and image decoding in later phases.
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
| 2 | Observation planner, local database, event history | Planned |
| 3 | SDR integration and receive-only signal workflows | Planned |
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
- `GET /api/docs` — interactive OpenAPI documentation.

Catalogue refresh uses public CelesTrak data and requires an internet connection. Once orbital elements are cached locally, position and pass calculations can run offline until the data becomes stale. Orbital elements age; always check their epoch and refresh when possible. Current positions are calculated snapshots, not continuous live telemetry.

## Configuration

See [.env.example](.env.example). ORBIT deliberately does not guess the station location. Set:

- `ORBIT_STATION_NAME`
- `ORBIT_LATITUDE`
- `ORBIT_LONGITUDE`
- `ORBIT_ELEVATION_M`

## Development

```bash
pip install -e ".[dev]"
pytest
```

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## Legal and safety

Use only receive-only workflows unless you have verified the applicable authorizations and operating conditions. Radio transmission, satellite uplinks, frequency use, and amateur-radio operation are regulated and depend on the service and equipment. See [docs/SAFETY.md](docs/SAFETY.md).

Autonomous movement must not be enabled on a physical mount until hard travel limits, an accessible emergency stop, safe cable routing, weather protection, and a tested manual recovery procedure are installed.

## License

ORBIT is released under the MIT License. See [LICENSE](LICENSE).
