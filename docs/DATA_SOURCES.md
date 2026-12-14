# Data Sources and Attribution

## CelesTrak

The Phase 1 catalogue client retrieves General Perturbations (GP) orbital element data in OMM JSON format from CelesTrak:

- Service: https://celestrak.org/
- Endpoint used: https://celestrak.org/NORAD/elements/gp.php
- Format: JSON / OMM
- Data is fetched only when a user triggers a catalogue refresh.
- ORBIT stores the retrieval timestamp and source label with its local cache.

Orbital elements are time-sensitive estimates. They are not precision ephemerides and can become stale. Low-Earth-orbit predictions are particularly sensitive to drag and manoeuvres. Always inspect element epoch and compare important predictions with another trusted source.

## Skyfield

Skyfield is used for time scales, satellite propagation, observer geometry, current sub-satellite points, and pass-event calculations:

- Documentation: https://rhodesmill.org/skyfield/
- Project: https://github.com/skyfielders/python-skyfield

## CesiumJS

The browser dashboard uses CesiumJS for its interactive 3D globe:

- Project and documentation: https://cesium.com/platform/cesiumjs/
- Loaded from the CesiumJS public distribution CDN.
- The globe is configured without Cesium ion terrain or imagery services.

## OpenStreetMap

The dashboard uses standard OpenStreetMap raster tiles for globe imagery:

- Tile service: https://tile.openstreetmap.org/{z}/{x}/{y}.png
- Attribution: © OpenStreetMap contributors
- Copyright and usage policy: https://www.openstreetmap.org/copyright

The OpenStreetMap tile service has a usage policy. Production deployments with substantial traffic should use a suitable commercial or self-hosted tile provider rather than assuming the community tile servers are an unlimited CDN.

## Future data integrations

Every additional data source must document its operator, terms of use, attribution requirements, update frequency, supported satellites, and whether access requires authentication or licensing. Do not bundle third-party data without permission.
