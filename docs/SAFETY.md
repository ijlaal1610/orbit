# Safety, Legal, and Operational Boundaries

ORBIT is a receive-first educational and experimental project. This document is engineering guidance, not legal advice.

## Radio operation

- ORBIT's SDR subsystem is receive-only; it has no transmitter functionality or transmit API.
- The RTL-SDR capture command is invoked without a shell and writes raw I/Q samples only.
- Capture settings are bounded by server-side frequency, sample-rate, duration, and output-size limits. These limits are resource controls, not a statement that every frequency or signal is lawful to receive.
- Receiving satellite signals and decoding particular services may have legal, privacy, licensing, or contractual constraints; verify the rules for the signal and service.
- Do not transmit, uplink, rebroadcast, jam, interfere with, or attempt to access protected communications.
- Amateur-radio transmission requires the applicable Indian authorization and must follow its operating conditions.
- Do not assume that an ISM, licence-exempt, or amateur allocation permits arbitrary power, bandwidth, antenna gain, encryption, or third-party traffic.
- Before purchasing or operating transmitting equipment in India, verify current requirements with the Department of Telecommunications / Wireless Planning & Coordination Wing and applicable regulations.

## Mechanical safety

A motorized dish can create pinch, crush, entanglement, and wind-load hazards.

Before physical automation:
- Use hardwired travel-limit switches.
- Provide a clearly accessible physical emergency stop that removes motor drive power.
- Ensure the controller defaults to stopped on boot, watchdog timeout, communication loss, or sensor disagreement.
- Add strain relief and cable-wrap limits.
- Secure the mast and mount for local wind loading.
- Do not operate during storms or unsafe wind conditions.
- Keep people, pets, and overhead lines clear of the movement envelope.
- Test with the reflector removed or with a low-risk dummy load before outdoor operation.
- Preserve a manual method to stow and recover the mount.

Software limits alone are not safety-rated. Critical limits must be enforced in hardware.

## RF and electrical safety

- Follow equipment manufacturers' limits for power, grounding, surge protection, and outdoor installation.
- Do not work on antenna wiring during lightning or storms.
- Keep antennas and masts away from overhead power lines.
- Do not look into optical equipment or concentrated sunlight.
- Avoid exposing RF front ends to signals beyond their rated input.

## Data and privacy

- Store only observations needed for the project.
- Do not record private communications or identify people from incidental signals.
- Keep the local API bound to localhost by default.
- Do not expose the dashboard to the public internet without authentication and a security review.

## Safe autonomy state machine

The planned controller must implement at least:
1. DISABLED — no movement allowed.
2. READY — sensors and limits validated.
3. TRACKING — bounded movement with feedback.
4. HOLD — motion stopped but system monitored.
5. FAULT — latched stop requiring inspection/reset.

Emergency stop must override every software state.
