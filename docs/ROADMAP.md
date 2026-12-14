# ORBIT Roadmap

## Phase 0 — Project foundation
- [x] Define scope and receive-first approach.
- [x] Document modular architecture.
- [x] Establish safety and legal boundaries.
- [ ] Confirm actual installation coordinates and dish measurements.

## Phase 1 — Software-only tracking
- [x] Python package and configuration skeleton.
- [x] FastAPI service and documented endpoints.
- [x] Skyfield-based pass prediction module.
- [x] CelesTrak catalogue refresh and local cache.
- [x] Browser dashboard.
- [x] Search catalogue by name, NORAD ID and international designator.
- [x] Calculate current sub-satellite positions from cached OMM data.
- [x] Interactive 3D Earth view with satellite markers.
- [ ] Validate pass predictions against an established tracker at the installation site.
- [ ] Add automated tests for orbital position calculations and API integration.

## Phase 2 — Observatory operations
- [ ] SQLite observation database.
- [ ] Mission and pass scheduling.
- [ ] Observation notes and event timeline.
- [ ] Data freshness and source provenance indicators.
- [ ] Export observation sessions as CSV/JSON.

## Phase 3 — Receive-only payloads
- [ ] SDR device discovery and capability reporting.
- [ ] Receive-only capture pipeline.
- [ ] Frequency/profile configuration with regional regulatory notes.
- [ ] Integrate SatDump or other appropriate decoders as optional external tools.
- [ ] Add signal-quality and recording metadata.
- [ ] Document antenna/feed suitability per satellite and band.

## Phase 4 — Hardware simulation
- [ ] Azimuth/elevation simulator.
- [ ] Motion planner and coordinate transforms.
- [ ] Soft limits and collision-envelope model.
- [ ] Telemetry protocol and heartbeat.
- [ ] Fault injection tests.

## Phase 5 — Physical mount
- [ ] Measure dish and mount geometry.
- [ ] Select motors based on load, torque, wind loading, and speed.
- [ ] Add absolute or homing position feedback.
- [ ] Install hard limit switches and physical emergency stop.
- [ ] Add cable wrap limits and weather protection.
- [ ] Bench-test with no antenna attached before outdoor operation.
- [ ] Require explicit commissioning checklist before enabling automatic motion.

## Phase 6 — Autonomous observatory
- [ ] Predict passes and rank observation opportunities.
- [ ] Schedule only compatible receive missions.
- [ ] Verify mount, weather, power, and data freshness before a pass.
- [ ] Abort safely on faults or unsafe weather.
- [ ] Record mission decisions and observation provenance.
- [ ] Provide manual override at all times.

## Non-goals unless separately authorized and designed
- Satellite uplinks or transmission.
- Cellular-network replacement.
- Unlicensed high-power radio operation.
- Guaranteed reception of every satellite.
