# ORBIT Software Architecture

## 1. Architectural goals

ORBIT separates orbital data, prediction, planning, observation storage, receiver operation, decoding, tracking, UI and hardware control. The backend is local-first. Cached orbital data and SQLite observation history remain local; no cloud database or telemetry upload is configured by default.

The current runtime is a Python 3.10+ application using FastAPI and Uvicorn. The dashboard is static HTML/CSS/JavaScript served by FastAPI.

## 2. High-level component map

```text
Browser dashboard (HTML / CSS / JavaScript / CesiumJS)
                    |
                    v
             FastAPI application
                    |
   +----------------+------------------------------+
   |                |              |               |
   v                v              v               v
Catalogue       Pass engine    Observations    Autonomy planner
CelesTrak       Skyfield       SQLite          Equipment + signals
   |                |              |               |
   +----------------+--------------+---------------+
                    |
                    v
          Mission controller
             |          |
             v          v
       Mount tracker   Receiver automation
       (simulator)          |
                            v
                     RTL-SDR capture
                            |
                            v
                         SatDump
                            |
                            v
                    Products + provenance

Future physical interfaces:
  SDR abstraction -> RTL-SDR / SoapySDR backends
  Mount interface -> controller MCU -> motors / encoders / limits / E-stop
```

## 3. Current modules

| Module | Responsibility | Current boundary |
|---|---|---|
| `api.py` | FastAPI app, routes, static UI, worker lifecycle and service orchestration | Local service; not an authenticated public service |
| `config.py` | Environment-backed station and data-directory settings | Coordinates must be explicitly configured |
| `catalogue.py` | CelesTrak GP/OMM retrieval, validation, cache and freshness | Public orbital elements; not precision ephemerides |
| `passes.py` | Satellite positions and pass-event prediction using Skyfield | Depends on usable cached elements and station coordinates |
| `autonomy.py` | Equipment profile, signal catalogue, compatibility, SatNOGS import, opportunity evaluation and scheduling | Compatibility is a planning filter, not a reception guarantee |
| `observations.py` | SQLite sessions, state updates, intelligence, exports and asset links | Large RF/product files are stored separately; DB stores associations |
| `sdr.py` | Device discovery and bounded simulated/RTL-SDR capture | Manual RTL-SDR capture plus simulator; capture resource caps apply |
| `satdump.py` | SatDump availability, curated profile metadata and offline job execution | Only supported profiles; no guarantee that output is scientifically valid |
| `satdump_products.py` | Safe discovery and preview of supported decoder products | Restricts paths/types/size; does not validate scientific correctness |
| `receiver.py` | Opt-in automatic RTL-SDR capture, decoder orchestration, status and observation association | One bounded capture segment per pass; no continuous retune |
| `tracking.py` | Satellite topocentric pointing, tracker and acquisition-time Doppler estimate | No hardware motor output |
| `mount.py` | Time-based azimuth/elevation simulator and software interlocks | Explicitly simulation-only |
| `controller.py` | Connects scheduled compatible missions to simulated tracking and receiver automation | No physical mount control |
| `src/orbit/web/` | Dashboard HTML, CSS and JavaScript | Browser assets and map imagery may require internet |

## 4. Data sources and trust

### Orbital catalogue
CelesTrak GP/OMM data is downloaded and cached locally. The record epoch and retrieval metadata matter. The background service refreshes the active catalogue on a configured interval (default six hours in the current service) and pauses autonomous scheduling when the cache is older than 24 hours.

### Radio signal metadata
The signal catalogue merges operator-curated entries with active, confirmed downlink records imported from SatNOGS DB. Operator entries take precedence. SatNOGS records are community-maintained and are retained with source/license attribution (CC BY-SA 4.0). Uplink fields are not used by the receive-only planner.

### Decoder profiles
The receiver chooses only a curated decoder profile when signal metadata is explicitly compatible. Current initial families include NOAA APT and Meteor LRPT/M2-X variants. Unknown modulation may be recorded as raw I/Q but must not be assigned an invented decoder.

## 5. Main data flow

1. Catalogue refresh obtains public orbital elements and stores a local cache.
2. Skyfield propagates cached records for the observer and predicts passes.
3. The planner filters candidate passes against station equipment and verified signal metadata.
4. Eligible passes are ranked and deduplicated into planned observation sessions.
5. The mission controller checks station configuration, catalogue freshness, scheduled window, signal compatibility and simulator interlocks.
6. The tracker calculates topocentric azimuth/elevation and updates the simulated mount.
7. If the separate receiver profile is enabled and compatible RTL-SDR hardware is detected, receiver automation computes acquisition-time Doppler correction and starts a bounded real capture.
8. Supported recordings are submitted to SatDump.
9. Captures, jobs and discovered products are linked to the same observation record.
10. The operator reviews mission history, receiver status, products and provenance.

## 6. Persistence

The data directory is selected by `ORBIT_DATA_DIR` (default `./data`). Current persistent artifacts include:
- Orbital catalogue cache and source/epoch metadata.
- `observations.sqlite3` for observation sessions and asset associations.
- Capture files and JSON metadata under the captures directory.
- SatDump job metadata, logs and output directories.
- Equipment, signal and receiver profile JSON files.
- Autonomy and receiver status JSON files.

Back up the complete data directory. Do not assume the Git repository contains operational observations or recordings.

## 7. API surface

The OpenAPI schema is exposed at `/api/openapi.json`; interactive docs are at `/api/docs`.

Core routes include:
- Health/station: `GET /api/health`, `GET /api/station`.
- Catalogue/positions/passes: `GET /api/satellites`, `GET /api/positions`, `POST /api/catalogue/refresh`, `GET /api/passes`.
- Observations: `GET/POST /api/observations`, `PATCH /api/observations/{id}`, `GET /api/observations/export`, intelligence and asset routes.
- SDR: `GET /api/sdr/devices`, `GET/POST /api/sdr/captures`, capture status/stop/spectrum/download routes.
- SatDump: `GET /api/satdump`, profiles, jobs, job products and safe image preview routes.
- Autonomy: equipment/signal/receiver profile and status routes.
- Mount: `GET /api/mount/status`, move/stop/emergency-stop/reset and tracking routes.
- OpenAPI: `GET /api/openapi.json`, `GET /api/docs`.

Consult the live OpenAPI schema for exact request/response fields; this document intentionally summarizes route families rather than duplicating every schema.

## 8. Concurrency and lifecycle

The application runs background workers for catalogue/autonomy and tracking/receiver coordination. Capture and decoder subprocesses are managed separately. Shutdown must stop an active capture and leave durable status. A segmented receiver redesign must explicitly handle capture/decoder concurrency and process recovery; the current one-active-capture/job state must not be extended by simply starting overlapping subprocesses.

## 9. Security boundary

The service is designed for local operation. Do not bind it to a public interface or expose it through a reverse proxy without authentication, authorization, CSRF/request-origin protections where applicable, rate limits, secrets handling, TLS and a security review. The current local API should not be treated as a multi-user security boundary.

## 10. Future interfaces

Introduce explicit interfaces before hardware support:
- `ReceiverBackend`: enumerate, validate capabilities, configure, start, stop, report health and metadata.
- `MountBackend`: connect, home, move, status/feedback, stop, emergency-stop and reset.
- A mission/observation event model for traceable state transitions.
- A durable queue for capture segments and decoder jobs.

Keep physical safety enforcement local to the motor controller and hardwired circuitry, not solely in the Python process.
