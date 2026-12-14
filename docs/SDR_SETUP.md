# SDR Setup and Receive-Only Capture

## Current capabilities

Phase 3 provides:

- Optional SoapySDR device enumeration when the Python bindings are installed.
- RTL-SDR device probing using rtl_test when available.
- RTL-SDR raw I/Q recording through rtl_sdr.
- A synthetic narrowband carrier plus noise simulator that works without an SDR device.
- FFT spectrum and waterfall analysis from completed I/Q recordings.
- Local JSON metadata and raw I/Q downloads.
- Dashboard and REST controls for centre frequency, sample rate, capture duration, and optional gain.

SatDump can be detected and launched for offline processing of completed real RTL-SDR recordings. ORBIT records the selected pipeline, command, return code, logs, and output directory. Simulated captures are rejected because synthetic I/Q is not RF data. Pipeline compatibility is signal-specific; selecting a pipeline does not guarantee a successful decode.

## Install RTL-SDR tools on Ubuntu / Zorin OS

~~~bash
sudo apt update
sudo apt install rtl-sdr
~~~

Connect an RTL-SDR compatible USB receiver. Check that the operating system detects it and that no other application has exclusive control. Some DVB-T kernel drivers may claim the tuner; follow the RTL-SDR project's device-specific instructions if that occurs. Do not blindly blacklist drivers without checking which USB device is affected.

Restart ORBIT and use **Scan for devices**. The dashboard reports whether rtl_sdr, rtl_test, and satdump executables are available. Hardware detection depends on USB permissions and the installed driver stack.

## Try the simulator first

Select **Simulator (no hardware)** and start a short capture. The generated .cu8 file contains synthetic random bytes and is explicitly labelled as simulated. It is useful for checking the API, file handling, and dashboard, not for testing RF reception or decoding.

## RTL-SDR capture

Select **RTL-SDR USB receiver** and set the receiver centre frequency, sample rate, and duration. Gain is optional; leaving it blank uses the device/tool default. Current server-side limits are:

- Centre frequency: 1 MHz to 6 GHz (the receiver's actual tuning range is narrower).
- Sample rate: 250 kS/s to 2.4 MS/s.
- Duration: 1 to 60 seconds.
- Maximum estimated file size: 256 MiB.
- One active capture at a time.

These broad validation limits do not mean the connected hardware supports every value. The RTL-SDR family generally has a narrower tuning range and device-specific sample-rate constraints; consult the exact receiver's specifications. The .cu8 file stores unsigned 8-bit interleaved I and Q samples. Its size is approximately sample_rate × duration × 2 bytes.

Capture files and JSON metadata are stored under:

~~~text
ORBIT_DATA_DIR/captures/
  capture-<id>.cu8
  capture-<id>.json
~~~

Back up this folder if you want to preserve recordings. IQ files can be large; check available disk space before increasing sample rate or duration.

## API

- GET /api/sdr/devices
- GET /api/sdr/captures
- POST /api/sdr/captures
- GET /api/sdr/captures/{id}
- POST /api/sdr/captures/{id}/stop
- GET /api/sdr/captures/{id}/download

Example simulator request:

~~~json
{
  "backend": "simulated",
  "frequency_hz": 145800000,
  "sample_rate": 250000,
  "duration_seconds": 2
}
~~~

Use backend = rtl_sdr to select a connected RTL-SDR compatible receiver. The API is intended for local use; do not expose it publicly without authentication and a security review.

## Frequency, antennas, and lawful reception

A centre frequency is a receiver setting, not a guarantee of compatibility or permission to receive a service. Antenna, feed, filtering, polarization, bandwidth, line-of-sight, and receiver front-end range all matter. A typical DTH LNB is designed for satellite television downlink bands and does not cover arbitrary VHF/UHF satellite frequencies. Do not assume that an LNB or dish can receive a signal merely because ORBIT can tune a frequency value.

Only receive signals you are permitted to receive. Do not attempt to decode private, encrypted, access-controlled, or otherwise protected communications. Do not transmit or uplink. Check applicable Indian rules and the receiver/antenna specifications before operation.

## Decoder status

SatDump is currently detected as an optional installed tool, but ORBIT does not launch it yet. The next decoder milestone is a profile-driven integration with explicit satellite, band, modulation, and decoder compatibility metadata, plus retention of decoder version and output provenance.
