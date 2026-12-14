# ORBIT Completion Checklist

Use this as the project-wide acceptance checklist. Checkboxes describe required completion, not assumptions. Items marked complete below are implemented in the documented software baseline; they are not necessarily hardware-validated.

## A. Core application

- [x] Python package and FastAPI service.
- [x] Local dashboard and OpenAPI documentation.
- [x] Configurable station and data directory.
- [x] Local-first storage model.
- [ ] Production configuration validation and migration strategy.
- [ ] Authenticated remote operation and security review, if remote access is required.
- [ ] Service manager, monitoring and log rotation.

## B. Orbital catalogue and prediction

- [x] CelesTrak GP/OMM retrieval and local cache.
- [x] Satellite search.
- [x] Current positions and pass prediction with Skyfield.
- [x] Source/epoch provenance and freshness gates.
- [ ] Compare predictions against independent trusted reference at installation site.
- [ ] Define acceptable prediction error and data-age policy for each target class.

## C. Observatory and mission planning

- [x] SQLite observation records and status management.
- [x] Notes, actual times, CSV/JSON export.
- [x] Asset links and mission intelligence.
- [x] Operator signal catalogue and equipment profile.
- [x] SatNOGS confirmed-downlink import with attribution.
- [x] Compatibility-aware ranking and duplicate-safe scheduling.
- [x] Background scheduler and stale-data gate.
- [ ] Detailed selection/rejection audit log.
- [ ] Resource arbitration for multiple receivers/mounts.
- [ ] Operator approval and unattended operating modes.

## D. Receiver and RF

- [x] SDR discovery and RTL-SDR CLI probe.
- [x] Manual RTL-SDR capture.
- [x] Synthetic test capture clearly labelled as synthetic.
- [x] Spectrum/waterfall analysis.
- [x] SatDump offline job integration for real captures.
- [x] Curated initial NOAA APT and Meteor LRPT/M2-X profiles.
- [x] Autonomous receiver profile and opt-in interlocks.
- [x] Real RTL-SDR bounded capture and observation association.
- [x] Acquisition-time Doppler correction.
- [x] Multi-segment full-pass capture orchestration (software-tested; physical RF pass not yet validated).
- [x] Per-segment Doppler recalculation and retuning between closed capture processes (software-tested).\n- [ ] Continuous retuning within a single running SDR capture.
- [x] Durable capture segment manifests and decoder queue primitives.\n- [x] Standalone SatDump queue worker with persisted job association and terminal outcomes.
- [x] Crash/restart recovery with duplicate prevention (in-flight work is marked interrupted; no unsafe automatic resume).
- [ ] SoapySDR autonomous capture backend.
- [ ] Device health, disk-space and sample-loss diagnostics.
- [ ] More decoder profiles only after signal-specific verification.
- [ ] Real RF capture and decoder acceptance test.

## E. Antenna and RF front end

- [ ] Confirm target satellite(s), downlink frequencies, bandwidth and polarization.
- [ ] Select antenna/feed for each intended band.
- [ ] Validate gain, beamwidth, impedance and feed compatibility.
- [ ] Select coax/connectors and estimate line loss.
- [ ] Determine LNA/filter requirements from link budget and interference survey.
- [ ] Add grounding, surge protection and weatherproofing.
- [ ] Bench-test receiver/antenna chain.
- [ ] Record measured reception performance.

## F. Mount and physical control

- [x] Software mount simulator.
- [x] Simulator soft limits, movement, stop and latched E-stop.
- [x] Satellite tracking integration in simulator.
- [ ] Mechanical design and load/wind calculations.
- [ ] Select mount, motors and drivers.
- [ ] Select controller and define communication protocol.
- [ ] Add encoder feedback and homing.
- [ ] Add hard travel-limit switches.
- [ ] Add hardwired physical emergency stop.
- [ ] Add watchdog and communication-loss stop.
- [ ] Add cable wrap/collision envelope and manual stow.
- [ ] Bench test without antenna.
- [ ] Outdoor calibration and supervised commissioning.
- [ ] Approve unattended movement only after safety sign-off.

## G. Operator experience

- [x] Dashboard for satellite, pass, observation, mount simulation and receiver controls.
- [x] Observation asset listing and supported product previews.
- [x] Segment timeline with capture state, byte count, Doppler frequency, inter-segment gaps and decoder status.
- [ ] Decoder queue and per-product status.
- [ ] Alerts for stale data, missing SDR, disk space, capture/decoder faults.
- [ ] Explainable mission ranking and rejection reasons.
- [ ] Operator runbook and troubleshooting guide.

## H. Reliability, tests and release

- [x] GitHub Actions CI for pytest and JavaScript syntax.
- [x] Baseline 84 passing tests.
- [x] Unit tests for segment planning, sequential capture coordinator and durable SatDump queue worker.\n- [x] Integrated autonomous segmented-receiver test suite.
- [ ] Backend hardware-in-loop tests.
- [ ] Security review for any non-local deployment.
- [ ] Backup/restore and upgrade/rollback verification.
- [ ] End-to-end RF acceptance record.
- [ ] Physical mount safety/commissioning record.
- [ ] Final documentation and release notes.
- [ ] Release tag and deploy-ready package.

## Completion rule

ORBIT is not complete merely because all software checkboxes are checked. A hardware-enabled release additionally requires real SDR reception, decoder validation, and a separately commissioned physical mount with hardwired safety systems. Keep receive-only scope unless separately reviewed and authorized.
\n\n## Incremental completion record — segment planning\n\n- [x] Implement deterministic pass segmentation bounded by capture duration and byte size.\n- [x] Validate timezone-aware pass windows and receiver limits.\n- [x] Unit-test contiguous segment boundaries, final short segments, UTC normalization and invalid input.\n- [ ] Connect planned segments to real capture execution, persistent manifests, Doppler retuning and queued decoding.\n

## Incremental completion record — durable segment state

- [x] Persist versioned per-observation segment manifests atomically and create them idempotently.
- [x] Validate ordered contiguous pass windows and enforce legal segment lifecycle transitions.
- [x] Persist decoder queue entries with duplicate protection, FIFO claiming and terminal states.
- [x] Recover in-flight records as interrupted without silently retrying potentially unsafe hardware/decoder work.
- [ ] Integrate persistence with live receiver capture, per-segment Doppler, SatDump processing and dashboard visibility.


## Incremental completion record — sequential segment execution component

- [x] Execute ordered RTL-SDR segments one at a time, waiting for the previous capture to finalize.
- [x] Recalculate Doppler and enforce both configured RF band limits before every segment.
- [x] Record actual segment timing, file bytes, capture path, inter-segment gap and failed/partial states.
- [x] Associate each recording with its observation and queue supported decoding work durably.
- [ ] Wire the coordinator into autonomous receiver lifecycle, implement SatDump queue worker and dashboard segment timeline.


## Incremental completion record — SatDump queue worker

- [x] Claim durable segment decode jobs in FIFO order.
- [x] Launch SatDump only against the corresponding real RTL-SDR capture.
- [x] Persist the SatDump job identifier and associate products with the originating observation and segment.
- [x] Record success/failure and avoid automatic retries after an unsafe or failed start.
- [x] Verify worker behaviour in GitHub Actions.
- [ ] Connect the worker to live autonomous receiver orchestration and expose queue state in the dashboard.


## Incremental completion record — autonomous segmented receiver

- [x] Wire the sequential segment coordinator into the live autonomous receiver.
- [x] Run the durable SatDump worker alongside capture progression without waiting for decoding before the next segment.
- [x] Keep segment manifests, decoder queue states and observation asset links durable.
- [x] Stop the active segment safely on operator/automation stop requests and mark unstarted segments skipped.
- [x] Test a complete three-segment autonomous pass and its three decoder jobs in CI.
- [ ] Add dashboard segment timeline, gap/truncation and per-product queue presentation.
- [ ] Complete physical RTL-SDR/RF acceptance testing; no hardware is currently available for this validation.


## Incremental completion record — segment monitoring UI

- [x] Add a live segment monitor to the autonomous receiver panel.
- [x] Show segment time windows, capture state, actual bytes, corrected frequency and inter-segment gaps.
- [x] Show per-segment decoder state and generated-product counts.
- [x] Refresh from persisted segment manifests and decoder queue state.
- [ ] Add explicit pass-level partial/truncation summary and richer per-product inspection.
- [ ] Validate the UI against a real RF capture.
