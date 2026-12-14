# ORBIT Safety and Failure Handling

## 1. Scope

ORBIT is receive-only. It has no transmitter/uplink path. This document is engineering guidance, not legal advice. Receiving and processing particular radio services may still be subject to applicable rules, privacy protections, licensing or service restrictions. Do not attempt to decode private, encrypted, access-controlled or protected communications.

## 2. Software safety already present

- Automatic scheduling is opt-in.
- Stale orbital catalogue blocks autonomous scheduling/tracking.
- Missing station coordinates or unconfigured equipment profile blocks autonomy.
- Signal compatibility requires explicit metadata; unknown signal details are not guessed.
- Receiver automation is separately opt-in and disabled by default.
- Autonomous receiver requires detected RTL-SDR hardware/tools; no simulated-radio fallback.
- Capture duration and file size are bounded.
- Corrected frequency is checked against configured antenna/receiver bands.
- Manual override stops automatic tracking and active capture.
- Emergency-stop state inhibits simulated mount movement.
- Mount simulator validates targets against configured elevation soft limits.
- Server shutdown attempts to stop active capture.
- Interrupted receiver jobs are marked rather than silently treated as complete.
- Decoder products are restricted to safe supported paths and types.

## 3. Critical physical safety requirements — not implemented yet

Before connecting a real motorized mount:
- Hardwired physical emergency stop accessible to the operator.
- Independent hard travel-limit switches.
- Controller-side limits and watchdog.
- Measured position feedback and homing.
- Safe stop on host/controller communication loss.
- Safe stop on encoder disagreement or sensor failure.
- Cable wrap/strain relief and rotation limits.
- Mechanical collision envelope.
- Structural and wind-load review.
- Weather/storm operating policy.
- Manual stow and recovery procedure.
- Motor power isolation and appropriate fusing.
- Bench testing with antenna removed before outdoor operation.

Software-only limits are not safety-rated and cannot replace hardwired protections.

## 4. Required controller state model

Recommended physical state machine:

- **DISABLED:** no motor output; automatic operation unavailable.
- **INITIALISING:** controller self-test and sensor checks.
- **HOMING:** controlled movement to a verified reference, subject to limits.
- **READY:** sensors, limits, heartbeat and power conditions valid.
- **TRACKING:** bounded motion with closed-loop feedback.
- **HOLD:** motion stopped while status remains monitored.
- **FAULT:** latched fault requiring inspection.
- **E_STOP:** hardwired emergency stop; motor drive power inhibited.

E-stop must override every state. Software reset must never clear a physically active E-stop circuit or unresolved fault.

## 5. Failure response matrix

| Failure | Required response |
|---|---|
| Orbital cache stale/missing | Block new autonomous mission; stop automatic tracking/capture as appropriate |
| Station coordinates missing | Block autonomous planning and tracking |
| Signal metadata incompatible/unknown | Reject automatic capture; do not guess frequency or decoder |
| SDR missing/disconnected | Stop capture, persist error and partial file metadata |
| Disk space low/full | Prevent new capture; finalize active segment safely if possible |
| Capture process exits unexpectedly | Mark failed/interrupted; preserve partial file and logs |
| Decoder fails/times out | Preserve raw capture; mark decoder job failed; do not lose observation |
| SatDump queue backlog | Apply bounded queue/backpressure; prioritize scheduled capture |
| Host process restart | Recover durable jobs/files; mark uncertain active work interrupted; avoid duplicate capture |
| Controller heartbeat lost | Physical controller stops motors locally |
| Encoder/limit disagreement | Latch fault and inhibit motion |
| Physical E-stop activated | Remove motor drive power independently of host |
| Unsafe weather/power | Inhibit movement/capture according to site-specific operating policy |

## 6. Operator priority

Manual override must take priority over autonomy. A physical E-stop must take priority over all software commands. Re-enabling autonomy after a manual intervention or fault should require explicit operator action and a clear status indication.

## 7. RF/electrical and installation precautions

- Keep antennas/masts away from overhead power lines.
- Use suitable grounding, bonding and surge protection.
- Do not work on outdoor antenna wiring during lightning or storms.
- Observe equipment maximum RF input and bias-tee power limits.
- Use weather-rated enclosures and strain relief.
- Follow supply, fuse and isolation ratings.
- Do not assume that a DTH LNB covers VHF/UHF satellite signals.
- Do not expose the local API to the public internet without authentication and security review.

## 8. Incident and recovery records

Every fault should retain timestamp, component, active observation, device identity, state before/after, error code/message, operator action, affected files and recovery outcome. Preserve raw I/Q and logs when safe; never relabel incomplete data as a successful full-pass observation.
