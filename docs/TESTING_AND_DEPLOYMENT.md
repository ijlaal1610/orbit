# ORBIT Testing, Commissioning and Deployment

## 1. Current CI baseline

Repository workflow: `.github/workflows/tests.yml`.

Current checks:
- Install project with development dependencies.
- Check dashboard JavaScript syntax with Node.
- Run pytest.

Baseline recorded for commit `c5d579674e5d7afc08bb7b76369e3cbc29573abd`:
- GitHub Actions run: [49282545563](https://github.com/ijlaal1610/orbit/actions/runs/49282545563)
- Result: success.
- Test count: 84 passed.

This is a software baseline only. It does not represent physical RF, antenna or motor validation.

## 2. Software test layers

### Unit tests
- OMM parsing and catalogue freshness.
- Position/pass calculations and coordinate conversions.
- Equipment and signal compatibility.
- Opportunity ranking and duplicate scheduling.
- Observation storage, updates, exports and asset links.
- Mount simulator limits, slew, stop and E-stop.
- Doppler correction calculations.
- SDR validation, device detection and capture lifecycle.
- Receiver opt-in, no-simulator fallback, decoder selection and duplicate prevention.
- SatDump profile validation and product path safety.

### API/integration tests
- Health, station, catalogue, pass and observation routes.
- Asset associations and exports.
- SDR and SatDump job endpoints.
- Autonomy/receiver profile save and status.
- Mount and tracking routes.
- Service shutdown and subprocess cleanup.

### Frontend checks
- JavaScript syntax.
- Dashboard API integration and state rendering.
- Manual operator controls and safety status.
- Responsive usability and error display.

## 3. Tests still required

- Segmented capture across long pass.
- Segment order, overlap/gap policy and durable queue.
- Doppler retune between segments.
- Capture/decoder concurrency and backpressure.
- Stop during segment and finalize metadata.
- SDR disconnect, disk-full, subprocess timeout and crash.
- Restart recovery and duplicate suppression.
- SoapySDR backend hardware-capability validation.
- Product partial/full labelling and any supported assembly.
- Physical controller protocol and watchdog simulation.
- API authentication/security tests before remote exposure.
- Backup/restore and database/profile migration tests.

## 4. Hardware commissioning stages

### Stage A — SDR bench
1. Install RTL-SDR driver/tools and SatDump.
2. Confirm exact device identity and supported tuning range.
3. Confirm antenna/feed band and polarization.
4. Check USB permissions and device contention.
5. Capture known/authorized test signal.
6. Inspect spectrum and sample metadata.
7. Decode with the correct profile and review output.

### Stage B — long-pass receiver
1. Test segment planner with simulated clock/data.
2. Run real pass with all segment metadata.
3. Check retune events and time coverage.
4. Verify raw files and decoder queue.
5. Confirm products and observation provenance.
6. Repeat and document missed samples/gaps.

### Stage C — mount controller bench
1. Test controller disconnected from motors.
2. Validate protocol, watchdog and fault handling.
3. Validate encoder feedback and homing.
4. Test hard limits and hardwired E-stop.
5. Test motor driver with no antenna/low-risk load.
6. Confirm power loss and communications loss stop behaviour.

### Stage D — outdoor commissioning
1. Review mast structure, wind loads, grounding, lightning and weatherproofing.
2. Calibrate azimuth reference to true north and elevation.
3. Verify cable wrap and collision envelope.
4. Operate under supervision with conservative limits.
5. Compare measured pointing to predicted satellite azimuth/elevation.
6. Test manual override and E-stop.
7. Only then approve unattended operation with written limits.

## 5. Installation and service

Existing installation instructions target Linux/Zorin OS/Ubuntu and Python 3.10+. Typical service command:

`uvicorn orbit.api:app --host 127.0.0.1 --port 8000`

The repository includes local setup documentation. A production deployment still needs:
- Dedicated service account and least privilege.
- systemd unit and restart policy.
- Explicit data directory and permissions.
- Log rotation and monitoring.
- Firewall rules; bind localhost unless secured.
- Authentication/authorization before remote access.
- TLS/reverse proxy only after security review.
- Disk quota/free-space alerts.
- Backup/restore procedure for the full data directory.
- Upgrade and rollback procedure.
- Separate configuration for development, bench and production.

## 6. GitHub Pages

The Pages workflow deploys the static `docs/` demo. It is not the live FastAPI backend and cannot access local SDR hardware or run SatDump. Publishing requires GitHub Pages source to be configured as GitHub Actions in repository settings.

## 7. Release gate

A release candidate is ready only when:
- CI is green on the release commit.
- All roadmap P0/P1 issues are closed or explicitly documented.
- Install/upgrade/backup/restore have been tested.
- No false claims are made about hardware validation.
- RF and mechanical commissioning records are attached for any hardware-enabled release.
