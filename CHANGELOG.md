# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
releases are tagged `vX.Y.Z`.

## [0.1.0] - 2026-12-03

First release.

### Added

- **Trumore Connect** integration for Home Assistant: headless Keycloak
  login (authorization-code + PKCE, same flow as the Trumore app),
  automatic token refresh, re-authentication flow when the password changes.
- Sensors: traction battery state of charge (%), estimated range (km),
  battery energy (kWh), four tyre pressures (PSI), odometer (km), outside
  and inside temperature (°C), 12 V auxiliary battery (%), telemetry
  timestamp.
- Trip computer sensors: last trip (distance, duration, average
  consumption, average speed, time) and since-reset totals.
- Read-only `text` entity mirroring the current drive mode.
- GPS `device_tracker` with zone support (the vehicle position reported by
  the Trumore cloud), plus raw `gps_latitude`/`gps_longitude` diagnostic
  sensors.
- Configurable polling interval in the integration Options
  (default and minimum 10 minutes).
- Resilient readings: impossible/placeholder values from the cloud
  (e.g. range ≥ 900 km, the app's "--" case) or a sleeping vehicle keep
  the last valid value instead of dropping entities to `unknown`.
- The device-level battery indicator always reflects the traction battery;
  the 12 V auxiliary battery is a diagnostic entity without the `battery`
  device class (the frontend picks the badge from the first battery-class
  sensor on the device and ignores entity categories).

### Notes

- Unofficial integration; not affiliated with, endorsed by or sponsored by
  TOGG or Trumore. See README (Disclaimer) and LICENSE.
