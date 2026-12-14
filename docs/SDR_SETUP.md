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

## SatDump offline processing

Install SatDump separately and ensure the `satdump` executable is available on the same host and PATH used to run ORBIT. The dashboard checks the executable and reports its version. Select a completed real RTL-SDR capture and choose a curated decoder profile in the dashboard. The initial catalogue includes NOAA APT, Meteor-M2 LRPT 72k, Meteor-M2-X LRPT 72k, and Meteor-M2-X LRPT 80k. The API also retains the lower-level pipeline-ID input for compatibility. ORBIT launches the documented offline CLI form:

~~~text
satdump pipeline <pipeline_id> baseband <capture.cu8> <output-directory> --samplerate <sample-rate> --baseband_format cu8
~~~

The integration uses an argument array (not a shell), restricts pipeline identifiers to lowercase letters, numbers, underscores, and hyphens, allows one processing job at a time, and stops waiting after 30 minutes. Job status, return code, stdout/stderr excerpts, and output directory are stored under `ORBIT_DATA_DIR/satdump/`. The output directory is preserved for inspection. After a job finishes, ORBIT discovers supported image products (PNG, JPEG, WebP, BMP, TIFF) and common metadata files (JSON, GeoJSON, CSV, TXT, XML, KML). It records each product's relative path, size, media type, kind, job ID, and source capture ID. Image files are previewed in the dashboard. Product listing is capped at 250 entries and 100 MiB per file; hidden files, unsupported extensions, and symlinks are ignored. Preview requests are constrained to image files within the selected job output directory. A completed SatDump process does not prove that a product is a valid or scientifically usable satellite image.

API endpoints:

- `GET /api/satdump` — SatDump availability and version.
- `GET /api/satdump/profiles` — curated decoder profile catalogue, including parameter schemas.
- `GET /api/satdump/jobs` — list processing jobs.
- `POST /api/satdump/jobs` — start offline processing with `capture_id`, `profile_id`, and optional `parameters`.
- `GET /api/satdump/jobs/{id}` — inspect a processing job.
- `GET /api/satdump/jobs/{id}/products` — list supported products for a finished job.
- `GET /api/satdump/jobs/{id}/products/{path}` — preview a supported image product from that job.

The profile catalogue identifies the SatDump pipeline, satellite family, signal type, broad band, input format, and cautions. It deliberately does not invent exact tuning frequencies or universal sample rates. The dashboard exposes allow-listed parameters for NOAA APT (satellite number, recording timestamp, timestamp alignment, noise reduction, unsynchronised image saving, telemetry wedge cropping, crop threshold, and WAV output) and Meteor LRPT (satellite override, missing-line repair, maximum fill length, and Reed-Solomon checking for the 72k M2-X pipeline). Parameter values are validated against each profile before they are passed as CLI options. Unset fields are left to SatDump's own defaults. Consult the [official SatDump pipeline documentation](https://docs.satdump.org/md_docs_2pages_2Pipelines.html) before choosing a pipeline. Synthetic captures cannot be processed through this workflow, and successful command execution alone does not establish that decoded products are scientifically valid.


## Observation asset provenance

Completed captures, SatDump jobs, and individual decoded products can be attached to an observation session in the dashboard. The observation record stores links, not copies of the large I/Q or image files. Linking a SatDump job or product also links its source capture, preserving the provenance chain. Supported API routes:

- `GET /api/observation-assets` — list all session asset links.
- `GET /api/observations/{id}/assets` — list links for one session.
- `POST /api/observations/{id}/assets` — attach a `capture`, `satdump_job`, or `product` (product requires its relative output path).
- `DELETE /api/observations/{id}/assets/{asset_link_id}` — remove an association without deleting the underlying recording or product.

Only finished captures and finished decoder jobs can be linked. Product paths must match a discovered product inside the corresponding SatDump output directory. Simulator captures remain explicitly labelled as simulated.
