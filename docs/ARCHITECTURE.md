# ORBIT Architecture

## Design principles

- **Receive-first:** no transmit path is implemented in the initial phases.
- **Offline-capable core:** cached orbital elements can be used without a live internet connection.
- **Hardware-independent:** the API and scheduler must work with a simulator.
- **Explicit provenance:** every catalogue record carries its source and epoch where available.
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
       +---- Orbit engine (Skyfield)
       |
       +---- Pass predictor
       |
       +---- Observation planner / local database (future)
       |
       +---- Hardware abstraction layer (future)
                    |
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

All internal timestamps should be timezone-aware UTC. The dashboard may display local time, but stored events remain UTC with explicit offsets when serialized.
