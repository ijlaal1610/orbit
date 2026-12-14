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
- [ ] Add automated tests for orbital calculations and API integration.

## Phase 2 — Observatory operations
- [x] Local SQLite observation database.
- [x] Schedule observation sessions with satellite and time-window metadata.
- [x] Track planned, observing, completed, and skipped sessions.
- [x] Store notes and actual observation start/end times.
- [x] Preserve orbital data source and epoch provenance per session.
- [x] Observation history and status filtering in the dashboard.
- [x] Export observation history as CSV and JSON.
- [x] Add reviewed batch scheduling from predicted passes with duplicate prevention.
- [x] Add chronological mission timeline with upcoming, active, completed, skipped, and derived missed states.
- [x] Add mission intelligence summary and next-session overview.
- [x] Surface linked recording/product counts in the mission timeline and connect timeline entries to full mission details.
- [x] Preserve stored observation status when deriving a missed state; no automatic status mutation.

## Phase 3 — Receive-only payloads
- [x] SDR device discovery and capability reporting (SoapySDR and RTL-SDR CLI probe).
- [x] Bounded receive-only IQ capture pipeline for RTL-SDR compatible devices.
- [x] Synthetic capture backend for software testing without hardware.
- [x] Capture metadata, status history, and raw IQ downloads.
- [x] Dashboard controls for backend, centre frequency, sample rate, duration, and gain.
- [x] Enforce capture duration, sample-rate, frequency, and file-size limits.
- [x] SatDump CLI discovery and version reporting.
- [x] Safe offline processing jobs for completed real RTL-SDR .cu8 recordings.
- [x] Initial curated NOAA APT and Meteor LRPT decoder profiles with documented pipeline IDs and compatibility cautions.
- [x] Profile-specific parameter forms and allow-listed validation for initial NOAA/Meteor profiles.
- [x] Discover supported SatDump image and metadata products with job/capture provenance.
- [x] Expose safe product listing and image-preview API endpoints.
- [x] Link captures, SatDump jobs, and individual decoder products to observation sessions.
- [x] Synthetic I/Q signal generation for hardware-free development.
- [x] FFT spectrum and waterfall visualisation for completed recordings.
- [x] Link capture records to observation sessions.
- [ ] Document antenna/feed suitability per satellite and band.

## Phase 4 — Hardware simulation
- [x] Add software-only azimuth/elevation state and coordinate transforms.
- [x] Simulate independent axis slew rates and shortest-path azimuth movement.
- [x] Add configurable elevation soft limits and target validation.
- [x] Add stop and latched emergency-stop interlocks.
- [x] Expose mount status and controls through the API and dashboard.
- [x] Verify mount motion and safety behaviour with deterministic tests.
- [x] Convert current satellite topocentric positions to azimuth/elevation pointing.
- [x] Simulate continuous satellite tracking through dashboard polling, with horizon and soft-limit checks.
- [ ] Add collision-envelope model, telemetry heartbeat and fault injection.

## Phase 5 — Physical mount
- [ ] Measure dish and mount geometry.
- [ ] Select motors based on load, torque, wind loading, and speed.
- [ ] Add absolute or homing position feedback.
- [ ] Install hard limit switches and physical emergency stop.
- [ ] Add cable wrap limits and weather protection.
- [ ] Bench-test with no antenna attached before outdoor operation.
- [ ] Require explicit commissioning checklist before enabling automatic motion.

## Phase 6 — Autonomous observatory
- [x] Predict upcoming passes and rank compatible receive opportunities.
- [x] Schedule only compatible receive missions with duplicate prevention.
- [x] Verify orbital catalogue freshness, station coordinates, equipment profile, and signal compatibility before simulated tracking.
- [ ] Verify physical mount, weather, and power before a real pass.
- [ ] Abort safely on faults or unsafe weather.
- [x] Preserve orbital epoch and CelesTrak provenance in scheduled sessions.
- [x] Import active confirmed satellite downlinks from SatNOGS DB with source and licence attribution.
- [x] Run unattended catalogue refresh and compatible mission scheduling with stale-data gates.
- [x] Automatically track scheduled compatible passes on the software mount simulator.
- [ ] Record detailed autonomous selection/rejection decision logs.
- [x] Add opt-in RTL-SDR receiver profile and hardware-detection interlocks.
- [x] Automatically tune a compatible downlink and record one bounded real-I/Q pass segment.
- [x] Link automatic captures and decoder jobs to their scheduled observation.
- [x] Automatically select curated NOAA APT / Meteor LRPT decoder profiles for supported signal metadata.
- [ ] Support multi-segment full-pass capture and recovery after server restarts.
- [x] Automatically select decoder profiles and process supported real captures.
- [x] Apply an acquisition-time Doppler frequency correction from orbital range rate.
- [ ] Add continuous Doppler-aware frequency retuning during long passes.
- [x] Provide manual override and emergency-stop priority in the simulator.
- [ ] Commission physical manual override and hardwired emergency stop.

## Non-goals unless separately authorized and designed
- Satellite uplinks or transmission.
- Cellular-network replacement.
- Unlicensed high-power radio operation.
- Guaranteed reception of every satellite.
\n\n## Phase 6 incremental progress — segmented receiver foundation\n- [x] Add deterministic, timezone-aware pass segment planning bounded by the configured duration and 256 MiB capture cap.\n- [x] Add unit tests for segment ordering, contiguous boundaries, UTC normalization and invalid configuration.\n- [ ] Integrate segment plans into autonomous capture execution and durable recovery.\n- [ ] Add per-segment Doppler retuning and decoder queue coordination.\n