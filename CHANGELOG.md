# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
releases are tagged `vX.Y.Z`.

## [0.2.0] - 2026-12-16

### Added
- Remote A/C: `switch.<model>_remote_a_c` (start/stop) and
  `number.<model>_a_c_target_temperature` (16–28 °C, 1 °C steps, matching
  the app — the target is stored while the A/C runs and sent with the next
  start, like the app does).
- `sensor.<model>_software_version`, `sensor.<model>_warranty_end` and
  `sensor.<model>_battery_warranty_end` — same data as the app's vehicle
  info screens (dates carry status and mileage limit as attributes).
- Market icon: brand assets moved to the repository root (`brand/`).

### Fixed
- Coordinates show `0.000000°` instead of "unavailable" before the first fix.
- The switch no longer bounces back after a successful stop (assumed state
  is written before the command runs).
- Remote start is read from the full command stream (the first reply is
  always a queued placeholder; the real result follows it). A rejected
  start is retried once after 10 minutes — the backend only accepts a new
  start that long after the previous climate command.

## [0.1.5] - 2026-12-14

### Changed
- README install section now leads with finding "Trumore Connect" in the
  Home Assistant Marketplace / HACS search (the repository is a catalog
  default); custom-repository and manual install moved to a fallback
  section. No code changes.

## [0.1.4] - 2026-12-04

### Changed
- Sensor translation keys are now lowercase (`tire_pressure_front_left` etc.)
  to satisfy Hassfest; entity names and IDs are unchanged.
- Brand images resized to the required 256x256 / 512x512.

## [0.1.3] - 2026-12-04

### Changed
- **Breaking (entity ID):** drive mode is now a sensor
  (`sensor.<model>_drive_mode`) instead of a `text` entity. The `text`
  domain implies the value can be edited, and Home Assistant groups text
  entities under "Controls" on the device page — but the Trumore app
  offers no way to set the drive mode (it does not even display it), so
  the state is a read-only observation and belongs in the sensor list.

## [0.1.2] - 2026-12-04

### Changed
- **Breaking:** the integration domain and folder were renamed from
  `trumore` to `trumore_connect` to match the integration's display name.
  Existing installs must remove the old "Trumore Connect" config entry and
  add the integration again after updating; entity IDs do not change.

## [0.1.1] - 2026-12-04

### Fixed

- 12 V battery and GPS latitude/longitude sensors now actually show their
  icons. The `mdi-name` (dash) icon format is not resolved by current
  Home Assistant frontends — those three entities rendered icon-less.
  Icons are now given in the standard `mdi:name` format:
  `mdi:car-battery` for the 12 V battery, `mdi:map-marker-radius` for
  the GPS coordinate sensors.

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
- The device-level battery indicator always reflects the traction battery.
  The 12 V auxiliary battery is a normal sensor deliberately left without
  the `battery` device class — the frontend computes the device battery
  badge from the first sensor whose device class is `battery` and ignores
  entity categories, so keeping it class-free pins the badge to the
  traction battery while both readings stay listed side by side.

### Notes

- Unofficial integration; not affiliated with, endorsed by or sponsored by
  TOGG or Trumore. See README (Disclaimer) and LICENSE.
