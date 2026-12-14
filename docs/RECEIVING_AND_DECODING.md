# ORBIT RF Reception, Doppler and Decoding

## 1. Receive-only signal path

```text
Satellite downlink
      |
      v
Band/polarization-matched antenna and feed
      |
      v
Optional filter / LNA / protection
      |
      v
SDR tuner and ADC
      |
      v
Raw complex I/Q samples (.cu8 for current RTL-SDR path)
      |
      v
ORBIT capture metadata + observation association
      |
      v
SatDump pipeline (supported signal only)
      |
      v
Image / telemetry / metadata products
      |
      v
Observation record and operator review
```

ORBIT does not transmit. The receive chain is only as good as the antenna/feed, RF environment, SDR and signal metadata.

## 2. Orbital and signal metadata

CelesTrak provides orbital elements, not radio frequencies or decoder protocols. ORBIT deliberately keeps orbital data separate from the signal catalogue. The planner uses operator-maintained signal records and active confirmed-downlink metadata imported from SatNOGS DB.

Imported community metadata is advisory. Confirm the exact satellite, active downlink, frequency, bandwidth, modulation, polarization and current operational status from reliable references before configuring a real station.

## 3. Current capture formats and controls

- RTL-SDR automatic capture invokes the real `rtl_sdr` tool.
- Current raw format is unsigned 8-bit interleaved I/Q (`.cu8`).
- Synthetic capture exists for UI and software tests only.
- Maximum autonomous recording size is 256 MiB per segment.
- The current automatic workflow captures one bounded segment for a scheduled pass.
- The receiver profile is opt-in and disabled by default.
- A detected RTL-SDR device and required command-line tools are mandatory.
- No synthetic fallback is permitted in autonomous reception.

Approximate `.cu8` storage:

`sample_rate × duration × 2 bytes`

The maximum file size may shorten the requested duration. The resulting recording must be labelled partial/truncated when it does not cover the full pass.

## 4. Current Doppler correction

The tracking code estimates satellite range rate by evaluating range immediately before and after the acquisition time. It applies a first-order correction:

`f_corrected ≈ f_nominal × (1 − range_rate / c)`

where positive range rate means the satellite is receding and received frequency is lower. The implementation stores nominal frequency, corrected frequency, offset and estimated range rate.

**Important:** this is acquisition-time correction only. It does not retune continuously while a capture is running. Continuous correction and per-segment retuning are remaining work.

## 5. Current decoder profiles

Initial curated decoder families:
- NOAA APT: SatDump pipeline `noaa_apt`; known NOAA spacecraft IDs are mapped only when the NORAD ID maps unambiguously (NOAA-15/18/19).
- Meteor LRPT: `meteor_m2_lrpt`.
- Meteor-M2-X LRPT: profile-specific M2-X pipelines including 72k/80k variants when metadata supports the choice.

Unknown or unsupported modulation can be recorded as I/Q where compatible, but must not be assigned an invented decoder. The selected profile and validated options are retained with the job.

SatDump is an external dependency. A successful process exit is not proof of a valid or scientifically useful product. Inspect image geometry, telemetry, timestamps, dropped lines, calibration and expected signal format.

## 6. Segment design still required

The current single-segment workflow must evolve into a pass-level coordinator.

Each segment should retain:
- Observation/pass identifier.
- Stable segment ID and monotonically increasing index.
- Planned and actual start/end times.
- Device/backend identity.
- Nominal and corrected centre frequency.
- Doppler offset and range-rate estimate.
- Sample rate, gain, PPM correction and sample format.
- File size, checksum, storage path and status.
- Stop reason, gap/overlap and truncation flags.
- Decoder job and product references.

The coordinator must calculate duration from the byte cap, stop/close a segment, retune safely, start the next segment, and preserve order. Decoder jobs should use a durable queue and must not block the next time-critical recording.

Products derived from a single segment must be labelled partial. Do not imply that multiple partial images form a complete pass unless a supported assembly procedure is implemented and validated.

## 7. Reception quality work

Future diagnostics should include:
- Signal level / noise floor estimates.
- Clipping and overload indicators.
- Frequency offset and retune history.
- Sample loss/USB overflow where the backend exposes it.
- Time synchronization quality.
- Capture gaps and exact coverage.
- Antenna pointing/position telemetry when physical hardware exists.
- Decoder warnings and product validation status.

## 8. RF validation procedure

1. Confirm legal/authorized receive scope and signal source.
2. Confirm antenna/feed/SDR frequency and polarization compatibility.
3. Confirm receiver tuning, sample rate, gain and clock correction.
4. Record a short test capture and inspect spectrum/waterfall.
5. Record a complete pass with exact start/end times and segment metadata.
6. Process with the matching curated SatDump profile.
7. Inspect products against expected reference characteristics.
8. Repeat to assess consistency and document limitations.
9. Preserve raw samples, logs, software versions and observation provenance.

Never claim a successful RF or decoder test based only on synthetic samples.
