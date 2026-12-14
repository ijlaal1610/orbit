# ORBIT Architecture

ORBIT is a local-first, receive-first satellite ground-station platform. Its software can plan and process observation missions without physical antenna automation. Hardware integrations are isolated behind explicit capability and safety boundaries.

![ORBIT system architecture](images/system-architecture.svg)

## Design principles

- **Receive-first:** no transmitter, uplink, or transmit API is implemented.
- **Offline-capable core:** cached orbital elements and local observation records remain usable without a live connection, subject to data age.
- **Hardware-independent planning:** scheduling and controller workflows can be exercised with the software mount simulator.
- **Explicit provenance:** catalogue source, orbital epoch, capture, decoder job, and product relationships are retained.
- **Fail-safe behaviour:** stale data, missing compatibility metadata, or failed safety checks must reject or stop an operation rather than guess.
- **Local data ownership:** the default database and recordings remain on the ORBIT host.

## Logical components

1. **Browser dashboard** — interactive globe, mission planning, observatory history, SDR and simulator controls.
2. **FastAPI application** — local API boundary and OpenAPI documentation.
3. **Catalogue service** — refreshes and caches public CelesTrak GP/OMM records.
4. **Orbit engine** — Skyfield position and pass calculations.
5. **Observatory service** — SQLite sessions, status, notes, exports, and asset links.
6. **Signal/equipment intelligence** — operator-maintained signal metadata, attributed SatNOGS downlink records, and station compatibility profiles.
7. **Autonomy scheduler/controller** — deduplicated compatible mission scheduling and simulated scheduled-pass tracking.
8. **Receiver orchestration** — opt-in RTL-SDR acquisition, bounded recordings, acquisition-time Doppler correction, and supported SatDump job dispatch.
9. **Software mount simulator** — azimuth/elevation movement model, soft limits, stop, and latched emergency stop.
10. **Future physical controller** — not implemented; must enforce critical limits locally in hardware.

## Data and mission flow

![ORBIT autonomous mission workflow](images/autonomy-workflow.svg)

The planner combines fresh orbital data, observer coordinates, equipment capabilities, and verified signal metadata. A pass is eligible only if the antenna and receiver profiles match at least one declared downlink. Missing signal metadata is incompatible; orbital elements are not a source of radio frequency or protocol information.

The scheduler is opt-in. It refreshes the active catalogue on its configured interval, refuses autonomous scheduling when the cache is older than the allowed freshness window, evaluates upcoming passes, and creates sessions with duplicate prevention. A separate controller tracks scheduled compatible windows on the software mount simulator. Manual controls and emergency stop take priority.

## Receive and decode flow

![ORBIT receive and decode pipeline](images/receiver-pipeline.svg)

The SDR layer discovers optional SoapySDR and RTL-SDR tools. Manual capture supports the simulator and RTL-SDR. The autonomous receiver is stricter: it requires an enabled receiver profile, a detected RTL-SDR device, and the real rtl_sdr executable. It has no simulated-radio fallback.

The current automatic receiver applies a Doppler correction calculated from orbital range rate at acquisition, records one bounded real .cu8 segment, associates it with the observation, and dispatches a curated SatDump profile for supported NOAA APT / Meteor LRPT signal metadata. The recording cap is 256 MiB. Continuous retuning, multi-segment full-pass capture, and restart recovery are not yet implemented.

Synthetic I/Q is labelled as simulated and is never passed off as an RF recording. SatDump output discovery is constrained to supported files inside the job output directory. A successful decoder process does not establish scientific validity of its products.

## Storage and provenance

- Orbital catalogue: local JSON cache under ORBIT_DATA_DIR.
- Observation sessions and asset links: SQLite database observations.sqlite3.
- SDR recordings: ORBIT_DATA_DIR/captures/.
- SatDump jobs and outputs: ORBIT_DATA_DIR/satdump/.
- Large recordings and products are linked to sessions, not copied into the database.
- Removing an asset association does not delete its source file.

## Coordinate and time conventions

- Latitude: decimal degrees, north positive.
- Longitude: decimal degrees, east positive.
- Elevation: metres above mean sea level.
- Azimuth: degrees clockwise from true north, 0–360.
- Elevation: degrees above the local horizon.
- Internal timestamps: timezone-aware UTC; dashboard display may use browser-local time.

Magnetic compass headings must not be treated as true-north references without applying local magnetic declination.

## Mount simulator and physical boundary

The software simulator models azimuth/elevation movement, shortest-path azimuth slews, independent axis rates, configurable elevation soft limits, target validation, stop, and a latched emergency stop. It can follow topocentric satellite positions while visibility and configured limits remain valid.

The simulator does not connect to GPIO, serial, USB motor controllers, encoders, or a physical antenna. Physical mount hardware is not implemented.

A future physical controller must enforce hard limits, watchdog behaviour, emergency stop, and safe boot state locally—not solely in the PC application. See [SAFETY.md](SAFETY.md).

## Radio metadata sources

The signal catalogue combines operator-maintained overrides with active, confirmed downlink records from the public SatNOGS DB REST API. ORBIT retains source identifiers, refresh timestamps, and CC BY-SA 4.0 attribution. Uplink fields are deliberately ignored. Community records can be incomplete or inaccurate; compatibility is a planning filter, not a guarantee of reception or decoding.

## Security and operating model

The API is designed for local use and is not an authenticated multi-user service. Do not expose it publicly without authentication and a security review. Radio reception and decoding remain subject to applicable law, privacy, licensing, and service restrictions. No transmission workflow is provided.
