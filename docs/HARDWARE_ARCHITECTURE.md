# ORBIT Hardware Architecture

## 1. Design objective

The hardware system should be modular and receive-only. ORBIT software runs on a host computer. An SDR receives RF and sends digital I/Q samples to the host. A directional antenna/feed is selected for a specific band and polarization. If automated pointing is required, a dedicated mount controller operates motors and reports measured position to the host.

No physical mount or SDR has been commissioned as part of the current software baseline.

## 2. Proposed system layout

```text
                    Outdoor antenna system
             [Antenna / dish / feed / filter]
                           |
                    Coax + grounding
                           |
                    [Receive-only SDR]
                           |
                       USB / LAN
                           |
                 [ORBIT host computer]
                 Linux / Python / FastAPI
                    |           |
              Local storage   Network/UI
                    |
             [Mount controller]  <--- command/status link
                    |
             Motor drivers + power
               |            |
          Azimuth motor  Elevation motor
               |            |
          Encoder/home   Encoder/home
          hard limits    hard limits
                           /
             Hardwired E-stop circuit
```

The mount controller and its safety circuit must be able to stop motion independently of the ORBIT host. A software E-stop alone is not sufficient.

## 3. Subsystems

### A. Host computer
Responsibilities:
- Run ORBIT API, dashboard, catalogue refresh, scheduler and database.
- Control supported SDR capture processes.
- Run SatDump processing.
- Store raw recordings and products.
- Communicate with mount controller.

Requirements:
- Stable Linux environment, Python 3.10+, USB connectivity and sufficient storage.
- Reliable power and cooling for unattended operation.
- Network access for catalogue refresh and browser assets; cached orbit calculations can work offline while data remains sufficiently fresh.
- UPS is strongly recommended for orderly shutdown and data integrity.

### B. Receive antenna and feed
The antenna must be selected for the target satellite downlink band and signal polarization. Selection depends on:
- Frequency range and bandwidth.
- Polarization (linear/circular and handedness where applicable).
- Gain and beamwidth.
- Feed impedance and matching.
- Mounting geometry and tracking accuracy.
- Cable type/length and expected loss.
- Local obstructions, roof/mast loading and wind exposure.

A DTH reflector is not automatically suitable for VHF/UHF satellite reception. Its LNB is designed for particular television downlink bands and cannot be assumed to cover unrelated satellite services. A reflector may be reusable only after a separate feed, geometry and RF suitability assessment.

### C. SDR receiver
Initial automatic receiver implementation supports RTL-SDR. Choose an exact device only after the target frequency, bandwidth, sample rate, oscillator stability, dynamic range, connector and host interface are known.

Future backend goal: SoapySDR-compatible receiver abstraction. Device discovery is not equivalent to capture support.

### D. RF front end
Depending on band and installation, consider:
- Band-appropriate low-noise amplifier (LNA).
- Band-pass/preselector filter to reduce out-of-band overload.
- Bias tee only when supported and correctly configured.
- Surge protection, grounding and weatherproof connectors.
- Low-loss coax and strain relief.

Do not power an LNA or bias tee until its voltage/current requirements and SDR bias-tee behaviour are confirmed. Avoid adding an amplifier without checking overload and noise performance.

### E. Antenna rotator / mount
A two-axis azimuth/elevation mount is the assumed automated geometry. Mechanical design must account for:
- Antenna and feed mass.
- Wind loading and projected area.
- Required slew speed and acceleration.
- Backlash, stiffness and pointing accuracy.
- Cable wrap and rotation limits.
- Bearing, corrosion and weather exposure.
- Mast/roof structural capacity.
- Manual stow and service access.

The current software simulator models azimuth/elevation movement only. It does not model wind, torque, backlash, collisions, cable wrap, encoder error or structural limits.

### F. Motor controller and sensors
A future dedicated controller (for example, a suitable microcontroller/industrial motion controller selected during detailed design) should own:
- Motor driver outputs.
- Encoder/position feedback.
- Homing sensors.
- Hard limit switches.
- Watchdog and communications timeout.
- Local motion limits and acceleration limits.
- Hardwired emergency-stop input/output.
- Fault reporting.

Do not choose a motor or driver based on generic software estimates. Calculate torque, gearing, current, thermal limits and wind loads from the final mechanical design.

### G. Power and weather
- Separate logic and motor power where appropriate.
- Correctly rated DC supply, fusing and isolation.
- Grounding and surge/lightning protection designed for the site.
- Weather-rated enclosures, glands and connectors.
- Drip loops, cable strain relief and corrosion protection.
- UPS for host/network and controlled shutdown.
- Safe shutdown/stow behaviour must be defined; never assume a motor can safely move during power failure.

## 4. Current versus future physical state

| Subsystem | Current status |
|---|---|
| Host software | Implemented and CI-tested |
| SDR discovery | Software support exists |
| RTL-SDR manual capture | Implemented, hardware-dependent |
| Autonomous RTL-SDR capture | Implemented as one bounded segment/pass |
| SoapySDR capture | Not implemented |
| Antenna/feed | Not selected/commissioned in this project baseline |
| Mount | Software simulator only |
| Physical motors/drivers | Not implemented |
| Encoders/home sensors | Not implemented |
| Hard limits/E-stop | Not implemented physically |
| Outdoor power/weather system | Not designed/commissioned |

## 5. Interface contracts to implement

### Receiver
The host should request capabilities and a capture plan. The backend must validate hardware-specific limits and return device identity, tuned frequency, sample rate, gain, timestamps, sample format, status and error state.

### Mount
The host sends a bounded target and receives measured position, target, velocity/state, limit state, heartbeat and faults. The controller must reject unsafe commands locally. On heartbeat loss or fault it stops motion.

## 6. Installation stages

1. Bench-test host and SDR with a suitable receive antenna.
2. Validate sample files and decoder chain before adding motors.
3. Build and test mount controller on bench with no antenna attached.
4. Validate encoders, homing, hard limits and physical E-stop.
5. Test mechanical movement with low-risk dummy load.
6. Install antenna with structural, grounding and weather review.
7. Calibrate pointing and verify cable wrap.
8. Commission one pass under operator supervision.
9. Only then consider unattended operation under documented limits.
