# ORBIT Software Roadmap — Remaining Implementation

This roadmap starts from the verified `main` baseline. Keep development on `main` until the project is complete, tested and deploy-ready. Do not use the `stationary-antenna` branch as part of this work.

## Priority 0 — Stabilise and document current state

- [x] Catalogue, prediction, observations and dashboard foundation.
- [x] Compatibility-aware mission planner and scheduler.
- [x] Software mount simulation and tracking controller.
- [x] RTL-SDR automatic capture and initial SatDump orchestration.
- [x] Acquisition-time Doppler correction.
- [ ] Reconcile older documents that describe earlier phases with current implementation.
- [ ] Add explicit event/state transition documentation and operational diagnostics.
- [ ] Audit API lifecycle, worker locking and subprocess cleanup.

**Acceptance:** docs match the code; tests describe current safety/receiver behaviour; no feature is described as physically validated without evidence.

## Priority 1 — Full-pass segmented reception

This is the next major engineering milestone.

1. Define a segment model: pass ID, observation ID, segment index, start/end timestamps, nominal/corrected frequency, sample rate, bytes, path, status and error.
2. Replace the single active-capture assumption with a durable segment coordinator. **[x]**
3. Calculate a safe segment duration from sample rate, format and the 256 MiB file cap. **[x]**
4. Split the scheduled pass into consecutive segments with controlled overlap or gap policy documented. **[x]**
5. Recalculate range rate and Doppler-corrected centre frequency before each segment. **[x]**
6. Retune only between stopped/closed capture processes unless the selected SDR backend explicitly supports safe live retuning. **[x]**
7. Ensure the decoder queue cannot starve or block capture scheduling. **[x]**
8. Keep each raw segment and each decoder job linked to the same observation. **[x]**
9. Mark segment products as partial; do not claim a full-pass composite unless a real merge/reconstruction step is implemented and validated.
10. Finalize current segment cleanly on pass end, manual override, E-stop, device loss or shutdown. **[x]**
11. Persist enough state to identify recoverable files after restart and avoid duplicate captures. **[x]**
12. Surface segment sequence, gaps, truncation and decoder queue state in the dashboard. **[x]**

**Tests:** pass longer than one segment; exact cap boundary; short pass; retune frequency changes; segment numbering/order; decoder slower than capture; stop mid-segment; device disconnect; disk full; process crash/restart; duplicate prevention; partial product labelling.

**Acceptance:** a long simulated mission creates an ordered, complete segment ledger; actual hardware run records the full available pass with documented gaps and no silent data loss.

## Priority 2 — Receiver abstraction and reliability

- Define backend interface and capability model.
- Keep RTL-SDR implementation as first backend.
- Add SoapySDR capture backend with device selection, gain modes, sample-rate validation and frequency retuning.
- Validate supported hardware settings against actual device capabilities, not only broad server-side bounds.
- Add device health/USB disconnect monitoring.
- Add subprocess timeouts, process-group cleanup and durable job states.
- Add storage quota/free-space checks and retention policies.
- Add structured receiver logs and error classification.
- Ensure decoder work can run in a controlled queue without blocking time-critical capture.

**Acceptance:** identical receiver orchestration works through each supported backend; unsupported settings fail before capture; stop/restart is deterministic.

## Priority 3 — Continuous Doppler and signal acquisition quality

- Extend range-rate correction from acquisition-time only to per-segment retuning.
- Evaluate continuous retune support for devices/backends that can safely change centre frequency during a capture.
- Track frequency error and retune events in metadata.
- Add optional frequency calibration/PPM measurement workflow.
- Add signal-level and clipping/saturation diagnostics where supported.
- Define pass acquisition margin, pre-roll and post-roll policy.
- Record time source and clock quality; investigate NTP synchronization and optional GNSS timing if justified.

**Acceptance:** controlled test vectors show corrected centre frequency follows predicted Doppler within a documented tolerance. A real RF validation is still required for final acceptance.

## Priority 4 — Decoder framework and data products

- Make decoder profiles versioned and testable.
- Track SatDump version and exact pipeline/options with every job.
- Add bounded job queue, concurrency limits, cancellation and timeout recovery.
- Improve product validation, thumbnails and large-file handling.
- Add per-segment decoder jobs and product association. **[x]**
- Add optional pass-level product assembly only for formats where technically supported.
- Add decoder health checks and clear "no product / partial / failed" states.
- Add more profiles only when downlink metadata, format, sample-rate needs and decoder support are verified.

**Acceptance:** fixture recordings and known reference outputs exercise each supported profile; output provenance identifies source capture/segment and exact decoder configuration.

## Priority 5 — Mission planner and operator experience

- Add detailed selection/rejection reason logs for each candidate.
- Add configurable minimum elevation, pass duration, signal confidence and priority weights.
- Show data freshness, signal source confidence, equipment compatibility and estimated capture storage.
- Add operator approval mode and configurable unattended mode.
- Add mission conflict/resource arbitration for one receiver and one mount.
- Add clear alerting for stale catalogue, missing device, low disk, failed decoder and missed pass.
- Add observation search/filter/export improvements.
- Add product gallery and pass/segment playback timeline.

**Acceptance:** operator can explain why a pass was selected/rejected and can override safely.

## Priority 6 — Service hardening and security

- Add explicit production configuration and validation.
- Add authentication/authorization before any non-local exposure.
- Add CSRF/request-origin protection where applicable, rate limits and secure headers.
- Add secrets policy and safe configuration export.
- Add structured logs, log rotation, health/readiness endpoints and metrics.
- Add data backup/restore and retention tooling.
- Add migration/versioning for JSON profiles and SQLite schema.
- Add systemd service template and upgrade/rollback instructions.
- Review static asset/CDN dependencies and map tile usage.
- Add dependency/security scanning and release build.

**Acceptance:** clean install, reboot recovery, backup/restore, upgrade and rollback all documented and tested.

## Priority 7 — Release validation

- [ ] All software tests pass in CI.
- [ ] API and dashboard smoke tests pass.
- [ ] Full-pass segmented receiver tests pass.
- [ ] SDR backend tests pass on supported devices.
- [ ] SatDump fixture tests pass for each released decoder profile.
- [ ] Actual receive-only RF pass is recorded and reviewed.
- [ ] Physical mount commissioning is separately signed off.
- [ ] Documentation, version, changelog and release artifacts are complete.

## Out of scope unless separately approved

- Satellite transmission/uplink.
- Decryption or access to protected communications.
- Claims of universal satellite compatibility.
- Guaranteed reception under all weather/obstruction conditions.
\n\n### Priority 1 progress — deterministic segment planning\n\n- [x] Add a reusable, timezone-aware segment planner that splits a pass into ordered, contiguous windows bounded by both configured duration and the 256 MiB I/Q file cap.\n- [x] Validate invalid time windows, sample rates, byte limits and excessive segment counts.\n- [x] Mark planned segments as partial when a pass requires multiple files and identify retune boundaries.\n- [ ] Integrate the plan with the autonomous receiver execution state machine, durable segment manifest and decoder queue.\n\nThe planner is implemented and unit-tested. It does not yet perform sequential hardware captures or guarantee gap-free reception; retune downtime must be measured by the execution layer.\n

### Priority 1 progress — durable segment ledger and decode queue

- [x] Add atomic, versioned per-observation segment manifests with idempotent creation and strict pass-window validation.
- [x] Persist segment capture lifecycle, actual timing/byte metadata, Doppler fields, stop reasons and product references.
- [x] Add a durable FIFO decoder queue with duplicate-capture protection and single-claim semantics.
- [x] Mark in-flight capture/decode work interrupted after restart while preserving queued work for a worker.
- [ ] Connect the ledger and queue to autonomous receiver execution and actual capture sequencing.\n- [x] Implement a standalone SatDump queue worker that claims durable jobs, persists SatDump job IDs, polls completion and records product associations.

This milestone implements persistence and state primitives only. It does not start SDR/SatDump processes, resume interrupted hardware work automatically, or claim full-pass reception.


### Priority 1 progress — sequential capture coordinator

- [x] Add a reusable coordinator that executes planned RTL-SDR segments sequentially and waits for each capture process to finish before starting the next.
- [x] Recalculate Doppler-corrected centre frequency and revalidate antenna/receiver bands at every segment boundary.
- [x] Persist actual capture timing, byte counts, capture paths, per-boundary gaps and capture failures in the segment manifest.
- [x] Link every segment recording to its observation and enqueue supported decoder work without waiting for SatDump.
- [ ] Integrate this coordinator into ReceiverAutomation and add a managed SatDump queue worker plus restart/operator recovery controls.

This coordinator is implemented as a separately tested execution component. It is not yet wired into the autonomous controller; real RTL-SDR hardware and RF timing remain unvalidated.


### Priority 1 progress — durable SatDump queue worker

- [x] Add a single-worker SatDump consumer for queued real RTL-SDR segment recordings.
- [x] Persist the SatDump job ID against both the queue entry and its segment before polling.
- [x] Record completed, failed and unavailable decoder outcomes without silently retrying failed jobs.
- [x] Link SatDump jobs and discovered products to their source observation; persist product metadata on the segment.
- [x] Add tests for queue claiming, job association, completion and start failure.
- [ ] Integrate the worker and segment coordinator into the live ReceiverAutomation lifecycle.
- [ ] Add dashboard queue/segment progress and explicit operator recovery controls.

The worker is implemented and CI-tested as a separate component. It does not yet consume work from the live autonomous receiver, and interrupted processing is intentionally not resumed automatically.


### Priority 1 progress — autonomous segmented receiver integration

- [x] Replace the live receiver's single-capture flow with the durable sequential segment coordinator.
- [x] Advance capture segments and the independent SatDump queue worker during receiver ticks.
- [x] Continue queued decoding after a pass ends, including when the mission controller is waiting for the next pass.
- [x] Route operator, manual-override, emergency-stop and shutdown stop requests through the segment coordinator.
- [x] Preserve interrupted state after restart and refuse to silently replay a pass with existing execution history.
- [x] Add an integration test for a three-segment pass, three queued decoder jobs and observation asset associations.
- [ ] Expose the segment timeline, gaps, truncation and decoder queue state in the dashboard.
- [ ] Validate the integrated workflow with a physical RTL-SDR and real RF pass.

The integrated workflow is software-tested with simulated capture-manager fixtures. This does not validate real RF reception, device retuning latency, sample loss or gap-free physical capture.


### Priority 1 progress — operator segment monitor

- [x] Display ordered segment windows and capture lifecycle states in the dashboard.
- [x] Display actual byte counts, corrected centre frequency, inter-segment gaps and decoder status.
- [x] Display decoder queue count/state and the number of products associated with each segment.
- [x] Refresh segment and decoder state from the durable manifest after asynchronous worker progress.
- [ ] Add richer per-product inspection and explicit partial/truncated pass summaries.
- [ ] Validate dashboard presentation against real SDR captures.

The segment monitor is backed by the existing autonomy status API and renders persisted manifest data. It is software-only; no physical receive session has been performed.
