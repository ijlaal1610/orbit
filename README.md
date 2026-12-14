<div align="center">

<img src="assets/orbit-logo.svg" alt="ORBIT — Autonomous Ground Station" width="620">

### An open-source, receive-first satellite ground station

Track satellites. Plan observations. Capture signals. Decode supported payloads.  
A software-first observatory designed to grow into a safely controlled physical station.

[Quick start](#quick-start) · [Capabilities](#capabilities) · [Architecture](#architecture) · [Roadmap](docs/ROADMAP.md) · [Safety](docs/SAFETY.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![API](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-38BDF8)
![Mode](https://img.shields.io/badge/Radio-receive--only-16A34A)
![Hardware](https://img.shields.io/badge/Physical%20mount-not%20implemented-F59E0B)

</div>

---

## What is ORBIT?

ORBIT is a modular satellite-observation platform. It brings orbital tracking, pass prediction, observatory session management, software mount simulation, receive-only software-defined radio (SDR), and offline payload processing into one local workstation.

The project follows a **software-first, receive-only** development path: build and test the planning and data workflow before introducing physical motion hardware. The tracking and observatory foundation can run on an ordinary Linux desktop or laptop.

> [!IMPORTANT]
> **Current engineering boundary:** ORBIT can plan compatible receive missions, automatically operate its software mount simulator, and—when explicitly enabled and compatible RTL-SDR hardware is present—record bounded real I/Q segments and launch supported SatDump profiles. It does **not** control a physical antenna mount. There is no transmit or satellite-uplink implementation.

## At a glance

| Area | Current state |
|---|---|
| Satellite catalogue and orbital calculations | Implemented; public catalogue refresh and local cache |
| Interactive 3D Earth dashboard | Implemented |
| Pass prediction and observatory log | Implemented |
| SDR discovery, bounded capture and signal analysis | Implemented; simulator and RTL-SDR paths |
| SatDump offline processing | Implemented for curated initial NOAA APT / Meteor LRPT profiles |
| Signal catalogue and compatibility-aware planning | Implemented; operator data plus attributed SatNOGS downlinks |
| Autonomous scheduling and simulated tracking | Implemented with opt-in controls and stale-data gates |
| Autonomous RTL-SDR acquisition and decoder orchestration | Implemented for supported profiles; bounded single-segment capture |
| Physical motors, feedback sensors and hardwired interlocks | Not implemented |

For exact task-level status, see the [roadmap](docs/ROADMAP.md). A checked software milestone does not imply physical hardware has been commissioned.

## Capabilities

### 01 — Satellite awareness
- Refresh and cache public CelesTrak GP/OMM satellite records.
- Search by satellite name, NORAD catalogue number, or international designator.
- Calculate current sub-satellite positions and display them on an interactive 3D Earth.
- Predict observer-specific rise, culmination, and set events with Skyfield.
- Retain catalogue source and orbital-element epoch provenance.

### 02 — Observatory operations
- Schedule and review observation sessions.
- Track planned, observing, completed, and skipped sessions.
- Record actual observation times and operator notes.
- View mission intelligence, chronological timelines, and linked assets.
- Export the local observation log as CSV or JSON.
- Keep the SQLite database on the ORBIT host; no cloud database is configured by default.

### 03 — Receive-only SDR and signal analysis
- Discover optional SoapySDR and RTL-SDR tooling.
- Capture bounded unsigned 8-bit interleaved I/Q recordings (.cu8).
- Use an explicitly labelled synthetic signal simulator without radio hardware.
- Inspect recordings with FFT spectrum and waterfall analysis.
- Enforce server-side frequency, sample-rate, duration, output-size, and single-active-capture limits.
- Preserve capture metadata and observation provenance.

### 04 — Offline decoding
- Detect SatDump and report its version.
- Run curated NOAA APT and Meteor LRPT pipeline profiles against completed real RTL-SDR recordings.
- Validate profile-specific parameters before execution.
- Discover supported image and metadata products.
- Preview safe image products and link jobs/products to their source observation.

A successful process exit is not proof that a product is scientifically valid. Consult [SDR setup and decoding notes](docs/SDR_SETUP.md).

### 05 — Autonomous mission workflow
- Combine orbital predictions with a station equipment profile and verified signal metadata.
- Reject candidates when required signal information is missing or incompatible; do not guess frequencies or modes from orbital elements.
- Schedule compatible passes with duplicate prevention.
- Apply catalogue freshness and configuration gates before autonomous scheduling.
- Track scheduled passes on the software-only azimuth/elevation simulator.
- Optionally orchestrate compatible RTL-SDR capture and supported SatDump decoding when the receiver profile is enabled and hardware is detected.
- Give manual controls and emergency-stop actions priority over simulated automation.

The initial automatic receiver performs acquisition-time Doppler correction. Continuous Doppler retuning, multi-segment full-pass capture, and restart recovery remain future work.

## Project visuals

The diagrams describe the current software boundaries. They are engineering diagrams, not screenshots of a live station.

<div align="center">
<img src="docs/images/system-architecture.svg" alt="ORBIT system architecture" width="100%">
<sub>System architecture · local services, data sources, receive pipeline and simulator boundary</sub>
</div>

<div align="center">
<img src="docs/images/autonomy-workflow.svg" alt="ORBIT autonomous mission workflow" width="100%">
<sub>Autonomous mission workflow · compatibility and safety gates before action</sub>
</div>

<div align="center">
<img src="docs/images/receiver-pipeline.svg" alt="ORBIT receive and decode pipeline" width="100%">
<sub>Receive pipeline · simulated data is kept separate from real RF recordings</sub>
</div>

## Architecture

ORBIT is organised around a local FastAPI service. The browser dashboard calls the API; services handle catalogue refresh, orbital calculations, planning, persistence, receiver orchestration, and the software mount.

**Core technologies:** Python 3.10+, FastAPI, Uvicorn, Skyfield, SQLite, NumPy, CesiumJS, RTL-SDR tools, optional SoapySDR discovery, and SatDump.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the detailed design.

## Quick start

### Requirements
- Python 3.10 or newer
- Linux recommended (Zorin OS / Ubuntu instructions are available)
- Internet access for initial dependency installation and public catalogue refresh
- A modern browser

No SDR, Raspberry Pi, ESP32, dish, or motor hardware is needed to run the software foundation.

### Install

~~~bash
git clone https://github.com/ijlaal1610/orbit.git
cd orbit

python3 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
pip install -e ".[dev]"

cp .env.example .env
~~~

### Configure the station

Edit .env and set the coordinates of the actual installation site:

~~~dotenv
ORBIT_STATION_NAME=
ORBIT_LATITUDE=
ORBIT_LONGITUDE=
ORBIT_ELEVATION_M=
# Optional; defaults to ./data
ORBIT_DATA_DIR=./data
~~~

Do not use guessed coordinates. The API can start without a configured observer, but pass prediction and station-relative automation require valid station coordinates.

### Run

~~~bash
uvicorn orbit.api:app --host 127.0.0.1 --port 8000 --reload
~~~

Open the dashboard at http://127.0.0.1:8000 and API reference at http://127.0.0.1:8000/api/docs. The 3D globe and map imagery require browser internet access. The local API and cached orbital calculations can operate separately when offline.

For a complete Linux setup, see [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Autonomous operation

Autonomy is deliberately opt-in and layered. Configure the station, equipment profile, and verified signal catalogue before enabling scheduling. The planner only selects passes with compatible antenna/receiver metadata. It does not derive radio frequencies or protocols from TLE/OMM data.

The background scheduler refreshes public orbital data and pauses scheduling when the cache is stale. The software mount controller can track scheduled compatible passes in simulation. The separate receiver controller requires an enabled receiver profile, detected RTL-SDR hardware, and the real rtl_sdr executable; it has no simulated-radio fallback.

Current automatic receiver limitations:
- RTL-SDR is the only automatically controlled receiver backend.
- Capture is bounded to 256 MiB per recording.
- The current workflow records one bounded segment per pass.
- Doppler correction is applied at acquisition, not continuously.
- Curated NOAA APT / Meteor LRPT profiles are the supported automatic decoder paths.
- Physical antenna movement is not implemented.

Read the [architecture](docs/ARCHITECTURE.md), [SDR setup](docs/SDR_SETUP.md), [roadmap](docs/ROADMAP.md), and [safety guidance](docs/SAFETY.md) before enabling unattended features.

## Data and API

The local data directory stores the orbital cache, observation database, capture files, and SatDump job outputs. The default observation database is ./data/observations.sqlite3. Large I/Q recordings and decoded products remain on the host.

| Endpoint group | Purpose |
|---|---|
| /api/health, /api/station | Service and station state |
| /api/satellites, /api/positions, /api/passes | Catalogue, positions and pass predictions |
| /api/catalogue/refresh | Refresh public orbital records |
| /api/observations, /api/observation-assets | Session history and provenance links |
| /api/sdr/devices, /api/sdr/captures | Receiver discovery and capture control |
| /api/satdump, /api/satdump/jobs | Decoder availability and offline jobs |
| /api/mount/* | Software mount simulator and tracking controls |
| /api/docs | Interactive OpenAPI reference |

The dashboard converts browser-local observation times to UTC before saving. Internal timestamps are timezone-aware UTC.

## Development and tests

~~~bash
pip install -e ".[dev]"
pytest
~~~

Contributions are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), review the [architecture](docs/ARCHITECTURE.md), and check the [roadmap](docs/ROADMAP.md) before proposing a change.

## Roadmap

Major remaining engineering work includes:
- Validate pass predictions against an established tracker at the installation site.
- Expand orbital/API integration tests.
- Document antenna/feed suitability by satellite and band.
- Add mount collision-envelope modelling, telemetry heartbeat, and fault injection.
- Design and commission physical mount hardware with feedback, hard limits, and hardwired emergency stop.
- Add detailed autonomy decision logs, multi-segment full-pass capture, restart recovery, and continuous Doppler retuning.

See the [full roadmap](docs/ROADMAP.md) for task-level progress. Completed items should remain marked complete as the project advances.

## Safety, legal use, and scope

ORBIT is receive-first and does not implement satellite uplinks or radio transmission. Receiving and decoding particular signals may still be subject to legal, privacy, licensing, or contractual restrictions. Verify applicable Indian rules and service conditions before operating.

A motorised dish can cause serious mechanical injury. Software limits are not safety-rated. Physical automation must not be attempted without hardwired travel limits, an accessible physical emergency stop that removes motor power, safe cable routing, weather protection, and a tested manual recovery procedure.

The local API is intended for localhost use and is not an authenticated multi-user service. Do not expose it to the public internet without authentication and a security review.

Read [docs/SAFETY.md](docs/SAFETY.md).

## Project documentation

| Document | Contents |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Components, data flows, autonomy and hardware boundaries |
| [Roadmap](docs/ROADMAP.md) | Phase-by-phase implementation status |
| [Installation](docs/INSTALLATION.md) | Linux installation, configuration and tests |
| [SDR setup](docs/SDR_SETUP.md) | RTL-SDR, capture limits, SatDump and provenance |
| [Safety](docs/SAFETY.md) | Radio, mechanical, electrical and privacy guidance |
| [Contributing](CONTRIBUTING.md) | Contribution workflow |

## Acknowledgements and data sources

- [CelesTrak](https://celestrak.org/) — public GP/OMM orbital data.
- [SatNOGS DB](https://db.satnogs.org/) — community-maintained satellite downlink metadata. Imported records retain source attribution and the dataset's CC BY-SA 4.0 terms.
- [Skyfield](https://rhodesmill.org/skyfield/) — orbital calculations.
- [SatDump](https://github.com/SatDump/SatDump) — satellite signal processing and decoding.

Community signal records may be incomplete or inaccurate. Treat them as planning inputs that require verification, not guarantees of reception.

## License

ORBIT is released under the [MIT License](LICENSE).

---

<div align="center">
<sub>ORBIT · Observe carefully. Automate responsibly. Receive only.</sub>
</div>
