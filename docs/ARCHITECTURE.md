# ORBIT Architecture

## Design principles

- **Receive-first:** no transmit path is implemented in the initial phases.
- **Offline-capable core:** cached orbital elements and the local observation database work without a live internet connection.
- **Hardware-independent:** the API and scheduler must work with a simulator.
- **Explicit provenance:** every catalogue record and planned observation retains its source and orbital epoch where available.
- **Fail-safe:** loss of control, stale data, or sensor disagreement must stop motion rather than guess.

## Logical components

```text
Browser dashboard
       |
       v
FastAPI application ---- Configuration / station profile
       |
       +---- Satellite catalogue service ---- CelesTrak GP data
       |
       +---- Orbit engine (Skyfield) / pass predictor
       |
       +---- Observation service ---- SQLite (observations.sqlite3)
       |          +---- Scheduled sessions and status
       |          +---- Notes and actual observation times
       |          +---- CSV / JSON export
       |
       +---- Hardware abstraction layer (future)
                    +---- Simulator
                    +---- ESP32 controller (future)
                    +---- Position feedback / limit switches
```

## Phase 1 data flow

1. The catalogue service downloads public GP/OMM data when explicitly refreshed.
2. The catalogue validates and stores the returned records in a local JSON cache.
3. Skyfield loads cached orbital elements and computes satellite positions.
4. The pass predictor computes rise, culmination, and set events for a configured observer.
5. FastAPI exposes results to the local dashboard and API clients.

## Phase 2 observation data flow

1. A user creates an observation session with a satellite identity and a timezone-aware UTC schedule.
2. ORBIT stores the schedule, status, notes, source label, and orbital element epoch in SQLite.
3. The user updates the session status and records actual observation start/end times and notes.
4. The dashboard displays history and filters by status; API clients can export CSV or JSON.
5. Stored timestamps are normalised to UTC. The local database is created automatically in `ORBIT_DATA_DIR`.

## Phase 3 receive-only capture flow

1. The device discovery endpoint checks optional SoapySDR bindings and the RTL-SDR command-line tools without transmitting.
2. A capture request is validated against frequency, sample-rate, duration, and estimated file-size limits.
3. The simulator writes explicitly labelled synthetic bytes, or the RTL-SDR backend invokes rtl_sdr with an argument list and no shell.
4. Raw unsigned 8-bit interleaved I/Q samples and JSON metadata are stored under ORBIT_DATA_DIR/captures.
5. Capture status and download endpoints expose the local recording to the dashboard.
6. SatDump is only detected as an installed tool at this stage; decoder execution and payload-specific profiles remain future work.

Only one capture may run at a time. The current API is intended for localhost use and is not an authenticated multi-user service.

## Storage

- Orbital catalogue cache: local JSON under `ORBIT_DATA_DIR`.
- Observation sessions: SQLite file `observations.sqlite3` under `ORBIT_DATA_DIR`.
- No remote database or telemetry upload is configured by default.

## Coordinate conventions

- Latitude: decimal degrees, north positive.
- Longitude: decimal degrees, east positive.
- Elevation: metres above mean sea level.
- Azimuth: degrees clockwise from true north, range 0–360.
- Elevation: degrees above the local horizon, range -90–90.

Magnetic compass headings must not be used as true-north references without correcting for local magnetic declination.

## Planned hardware abstraction

A future `MountController` interface will expose status, target, movement request, stop, and calibration operations. The simulator is developed first. Physical implementations must enforce limits locally on the controller, not only in the PC application.

## Time

All internal timestamps are timezone-aware UTC. The dashboard may display local time, but stored events remain UTC with explicit offsets when serialized.


## Autonomous receive-mission planning

The autonomy planner combines cached orbital elements, an operator-curated signal catalogue keyed by NORAD ID, and a station equipment profile. The profile expresses antenna and receiver frequency ranges plus supported modulation and polarization. A candidate is eligible only when at least one declared satellite signal matches every configured constraint. Missing signal metadata is treated as incompatible.

The planner predicts passes with Skyfield, computes culmination pointing, ranks eligible opportunities, and can create deduplicated observation sessions. Autonomy is opt-in. The opt-in background scheduler checks every five minutes, refreshes CelesTrak data after six hours, and refuses autonomous scheduling when the orbital cache is older than 24 hours. Automatic SDR capture and unattended physical mount tracking remain later milestones. No transmit path is present.


## Scheduled-pass tracking controller

A one-second controller loop observes planned mission windows. It starts the software mount tracker only when autonomy is enabled, the station coordinates and equipment profile are configured, the orbital cache is fresh, a scheduled satellite exists, and at least one verified signal matches the station's antenna and receiver. It stops at the end of the window or when visibility, catalogue freshness, or safety conditions fail. Manual movement, manual tracking, stop, and emergency stop override autonomous control. The controller reports simulation state only; it does not start SDR capture or control physical hardware.


## Radio metadata sources

The signal catalogue merges operator-maintained overrides with active, confirmed downlink records from the public SatNOGS DB REST API. ORBIT stores source identifiers, refresh timestamps, and CC BY-SA 4.0 attribution. Only downlink frequencies are imported; uplink fields are deliberately ignored. SatNOGS is community-maintained, so its entries are advisory and may be incomplete or inaccurate. The equipment compatibility filter is not a guarantee that a signal is receivable or decodable.
