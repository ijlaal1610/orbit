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

Skyfield is used for time scales, satellite propagation, observer geometry, and pass-event calculations:

- Documentation: https://rhodesmill.org/skyfield/
- Project: https://github.com/skyfielders/python-skyfield

## Future data integrations

Every additional data source must document its operator, terms of use, attribution requirements, update frequency, supported satellites, and whether access requires authentication or licensing. Do not bundle third-party data without permission.
