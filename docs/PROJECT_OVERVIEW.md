# ORBIT — Project Overview and Completion Definition

**Project:** ORBIT — receive-first autonomous satellite ground station  
**Repository:** https://github.com/ijlaal1610/orbit  
**Active development branch:** `main`  
**Current verified baseline:** commit `c5d579674e5d7afc08bb7b76369e3cbc29573abd`  
**Baseline CI:** 84 tests passed in GitHub Actions run [49282545563](https://github.com/ijlaal1610/orbit/actions/runs/49282545563).

## 1. Mission

ORBIT is a modular software platform intended to grow from a satellite-tracking workstation into an autonomous, receive-only satellite ground station. It should discover satellites and public signal metadata, determine whether a station can plausibly receive a downlink, predict and rank passes, schedule observations, point and track an antenna, record RF samples, decode supported signals, and preserve the resulting observations and provenance.

The design is receive-first. There is no satellite uplink or transmitter workflow in the current project scope.

## 2. What "complete" means

A complete software release must be able to:

1. Refresh and validate public orbital-element data.
2. Search and inspect the satellite catalogue.
3. Calculate current positions and local pass predictions.
4. Maintain station, antenna, receiver, and signal compatibility profiles.
5. Rank and schedule eligible passes without duplicate missions.
6. Track a scheduled satellite using a clearly identified mount backend.
7. Acquire real receive-only RF samples from supported hardware.
8. Maintain Doppler correction throughout a pass, not just at acquisition.
9. Segment long passes safely and queue/execute decoder work without losing recordings.
10. Decode explicitly supported signal formats and expose products with traceable provenance.
11. Recover safely from interruption, device loss, stale data, and operator intervention.
12. Provide a useful operator dashboard, diagnostics, logs, and exportable observation history.
13. Support installation, service startup, backup, upgrade, and secure operation.
14. Pass automated software tests and a documented hardware commissioning procedure.

A software test passing is not equivalent to a successful RF reception. Physical tracking and decoding must be commissioned with real equipment before they are described as field-validated.

## 3. Current state at the baseline

### Implemented
- Python package, FastAPI application, local dashboard and OpenAPI documentation.
- CelesTrak GP/OMM orbital catalogue ingestion and local cache.
- Skyfield satellite propagation, position calculations and pass predictions.
- SQLite observation/session history, notes, actual times, asset associations, CSV/JSON export and mission intelligence.
- SatNOGS DB active confirmed-downlink metadata import with attribution; operator-maintained signal records take precedence.
- Equipment compatibility profiles and compatibility-aware pass ranking/scheduling.
- Background catalogue refresh and autonomous scheduling with freshness gates and duplicate prevention.
- Software-only azimuth/elevation mount simulator, tracking controller, manual override and emergency-stop state.
- SDR discovery, manual RTL-SDR capture and synthetic test capture.
- FFT spectrum/waterfall analysis for recordings.
- SatDump offline processing for real RTL-SDR recordings, curated initial APT/LRPT profiles and safe product discovery/preview.
- Automatic receiver orchestration, opt-in RTL-SDR capture, observation linkage and supported decoder selection.
- Acquisition-time Doppler correction.
- Dashboard controls for station operations, mount simulation, receiver configuration and observation assets.

### Partially implemented / constrained
- Autonomous capture is RTL-SDR-only and records one bounded segment per pass.
- Capture file size is capped at 256 MiB per segment; a pass can be truncated.
- Doppler correction is calculated at acquisition only. It does not retune continuously during a capture.
- SatDump pipeline coverage is limited to curated supported signal profiles.
- The mount is a software simulator; no physical motor controller or position sensor is connected.
- SoapySDR device enumeration exists, but autonomous SoapySDR capture is not implemented.
- No physical RF validation has been performed because SDR hardware is not yet available.

### Not implemented
- Multi-segment full-pass capture and robust segment queue/recovery.
- Continuous Doppler-aware retuning.
- General SDR backend abstraction and autonomous SoapySDR control.
- Physical mount drivers, encoders, homing, hard limits and hardwired emergency stop.
- Hardware/weather/power interlocks.
- End-to-end RF validation on a real station.
- Production-grade authenticated multi-user deployment.

## 4. Operating assumptions

- Station location is an operator-supplied installation coordinate. Never infer a precise installation point from a city or IP location.
- Orbital elements are estimates with an epoch; they age and can become inaccurate, especially for LEO objects.
- A public downlink listing is not proof of reception, decoding, or permission to receive a particular service.
- Antenna, feed, polarization, filtering, cable loss, receiver range, local obstructions and weather all affect reception.
- A DTH dish/LNB is not a universal VHF/UHF satellite antenna/receiver.
- Synthetic I/Q is for software testing only and must never be represented as an RF observation.
- The physical station must remain receive-only unless a separate, legally reviewed project explicitly authorizes another scope.

## 5. Documentation map

- [Software architecture](SOFTWARE_ARCHITECTURE.md)
- [Implemented features](IMPLEMENTED_FEATURES.md)
- [Software roadmap](SOFTWARE_ROADMAP.md)
- [Hardware architecture](HARDWARE_ARCHITECTURE.md)
- [Hardware requirements](HARDWARE_REQUIREMENTS.md)
- [Reception and decoding](RECEIVING_AND_DECODING.md)
- [Safety and failure handling](SAFETY_AND_FAILURE_HANDLING.md)
- [Testing and deployment](TESTING_AND_DEPLOYMENT.md)
- [Completion checklist](COMPLETION_CHECKLIST.md)
- Existing operational references: [SDR setup](SDR_SETUP.md), [data sources](DATA_SOURCES.md), [installation](INSTALLATION.md), [safety](SAFETY.md), [roadmap](ROADMAP.md).

## 6. Status vocabulary

- **Implemented:** code exists on `main` and is covered by the current software baseline to the extent stated.
- **Partially implemented:** a limited path exists, but required production behaviour is missing.
- **Planned:** design/implementation work remains.
- **Hardware-dependent:** software can be prepared or simulated, but acceptance requires physical equipment.
- **Validated:** tested against the stated acceptance criteria. Never use this label for RF or mechanical behaviour that has only been simulated.
