# ORBIT Hardware Requirements and Selection Guide

This document is a requirements specification, not a purchase list. Exact hardware must be selected after the target satellites, downlink bands, antenna location, mechanical dimensions and budget are confirmed.

## 1. Required for a real receive-only station

| Item | Requirement | Current project status |
|---|---|---|
| Host computer | Linux-capable PC with stable USB, CPU/RAM for capture and decode, adequate storage | Software target exists; no final dedicated host specified |
| SDR | Receiver covering the selected downlink band and required bandwidth/sample rate | RTL-SDR supported by automatic capture; exact unit not commissioned |
| Antenna | Band- and polarization-appropriate antenna/feed | Not selected/validated |
| Coax/connectors | Correct impedance, connector compatibility and acceptable loss | Not specified |
| RF filtering/LNA | Selected from link budget and local RF environment | Not specified |
| Storage | Enough free space for raw I/Q and decoder output | Software cap exists; capacity/retention plan pending |
| Internet | Needed for initial package/catalogue refresh and dashboard map assets | Operational dependency documented |

## 2. Additional hardware for automated pointing

| Item | Requirement | Current project status |
|---|---|---|
| Azimuth/elevation mount | Rated for antenna mass, wind load and required movement | Not selected |
| Motors/actuators | Torque, speed, duty cycle and environmental rating calculated from mechanics | Not selected |
| Motor drivers | Compatible voltage/current, thermal and protection ratings | Not selected |
| Position feedback | Encoders or equivalent measured position feedback | Not implemented |
| Homing | Sensors/reference procedure for known position | Not implemented |
| Hard travel limits | Independent switches/interlocks | Not implemented |
| Emergency stop | Accessible hardwired stop that removes motor drive power | Not implemented |
| Controller | Independent MCU/industrial controller with watchdog and fault state | Not implemented |
| Power | Fused, rated motor/logic supplies; grounding and surge protection | Not designed |
| Enclosure | Weather-rated enclosure, glands and cable management | Not designed |

## 3. SDR selection criteria

Before buying an SDR, identify:
1. Lowest and highest target downlink frequency.
2. Signal bandwidth and required sample rate.
3. Required frequency stability/temperature drift.
4. Dynamic range and local interference conditions.
5. USB/network interface and host compatibility.
6. Connector and impedance.
7. Supported Linux drivers and capture API.
8. Whether it can tune between segments with acceptable downtime.
9. Whether its gain control, bias tee and clock correction are software-accessible.

The current automatic receiver implementation expects RTL-SDR tooling (`rtl_sdr`, `rtl_test`) and a compatible detected device. SoapySDR enumeration is optional discovery only; it does not yet provide autonomous capture.

## 4. Antenna selection criteria

Choose an antenna for the actual target signal, not simply for the fact that the target is a satellite.

Record:
- Frequency band and usable bandwidth.
- Gain versus elevation/azimuth.
- Beamwidth and pointing tolerance.
- Polarization and feed orientation.
- Impedance and feed-line requirements.
- Physical dimensions and mass.
- Wind load and mounting method.
- Whether it needs tracking or can receive a wide portion of the sky.
- Local noise and obstruction survey.

A fixed television dish/LNB is not a universal LEO satellite antenna. Reuse requires engineering validation of reflector, feed, frequency coverage, polarization, mount geometry and receiver chain.

## 5. Storage sizing

For unsigned 8-bit interleaved I/Q, approximate raw size is:

`bytes ≈ sample_rate_samples_per_second × duration_seconds × 2`

The current automatic capture enforces a 256 MiB cap per segment. Total storage must also include metadata, decoder working files, products, logs and retention headroom. Establish a disk-space threshold before unattended operation.

## 6. Mechanical sizing inputs

Do not select motors until these values are measured or calculated:
- Total rotating mass and centre of gravity.
- Maximum wind speed design basis and projected area.
- Bearing friction and imbalance.
- Required azimuth/elevation speed and acceleration.
- Gear ratio and backlash.
- Cable torque and wrap range.
- Structural deflection and pointing tolerance.
- Duty cycle and expected operating temperature.

Antenna and mast structural safety must be reviewed for the actual site. Software travel limits are not a substitute for mechanical stops or hardwired interlocks.

## 7. Suggested procurement sequence

1. Select one target signal and verify its current downlink metadata and decoding requirements.
2. Select antenna/feed and SDR as a matched receive chain.
3. Bench-test reception and decoding before purchasing motors.
4. Finalize mount geometry and mechanical load calculations.
5. Select motors, drivers, encoders and controller together.
6. Add hard limits, physical E-stop, power protection and weatherproofing.
7. Purchase optional LNA/filter/clock upgrades only when measurements justify them.

## 8. Purchase decision gate

No exact BOM should be approved until the project has a confirmed target band/satellite, intended antenna arrangement, physical installation measurements, and budget. A component that is suitable for one band or antenna may be unsuitable for another.
