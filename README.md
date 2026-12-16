# ha-trumore-connect

Unofficial Home Assistant integration shown as **Trumore Connect**, built for
**Trumore**, the TOGG connected-car
service. Adds battery state of charge, estimated range, battery energy,
tire pressures (PSI), odometer, cabin/outside temperature, trip computer
(last trip + since-reset), 12 V battery, drive mode and a GPS device tracker
for your TOGG vehicle — polled from the Trumore cloud, no extra hardware.

> This project is unofficial and not affiliated with, endorsed by, or
> sponsored by TOGG or Trumore. "Trumore" and "TOGG" are trademarks of
> their respective owners.

## Screenshots

![Trumore Connect](docs/screenshots/app-logo.png)

![device](docs/screenshots/device-info.png)

![sensors](docs/screenshots/sensors-vehicle.png)

![sensors](docs/screenshots/sensors-driving.png)

![diagnostic](docs/screenshots/diagnostic.png)

Serial number and GPS values are redacted.

## How it works

During setup you enter your Trumore e-mail and password **once**; Home
Assistant stores them in its own config-entry storage and keeps its own
Keycloak session (authorization-code + PKCE, exactly like the Trumore app's
built-in login) — refreshed automatically, with a re-auth flow if the
password ever changes.

Suggested entities for a single vehicle (device name = the vehicle's display
name in the Trumore app, e.g. `T10X`):

- `sensor.<model>_battery` — state of charge (%)
- `sensor.<model>_range` — estimated range (km)
- `sensor.<model>_battery_energy` — battery energy (kWh)
- `sensor.<model>_data_timestamp` — vehicle telemetry timestamp
- `sensor.<model>_tire_pressure_*` — four tyre pressures (PSI)
- `sensor.<model>_odometer` — odometer (km)
- `sensor.<model>_outside_temperature` / `..._inside_temperature` (°C)
- `sensor.<model>_12v_battery` — 12 V auxiliary battery (%); deliberately not
  `device_class=battery` so the device's battery badge always reflects the
  traction battery
- `sensor.<model>_drive_mode` — the drive mode currently selected in the
  vehicle (read-only mirror; the Trumore app does not allow setting it)
- `sensor.<model>_gps_latitude` / `..._gps_longitude` — raw GPS coordinates
  (diagnostic entities; the device tracker exposes them as attributes)
- `sensor.<model>_last_trip_*` / `sensor.<model>_trip_since_reset_*` — trip computer
- `sensor.<model>_software_version` — vehicle software version
- `sensor.<model>_warranty_end` / `sensor.<model>_battery_warranty_end` —
  warranty end dates; start date, status and mileage limit are attributes
- `device_tracker.<model>_position` — GPS position / zone state
- `switch.<model>_remote_a_c` — remote A/C start/stop. The backend only
  accepts a new start ~10 minutes after the previous climate command; a
  rejected start is retried once after that delay. After confirmation the
  vehicle reports "on" in under a minute; it auto-stops the remote A/C
  after 15 minutes.
- `number.<model>_a_c_target_temperature` — remote A/C target (16–28 °C).
  Like the app, the value cannot be changed while the A/C is running; it is
  stored and sent with the next start command.

Values are kept from the last valid reading when the vehicle is asleep or the
cloud returns a placeholder ("--"), so entities do not drop to `unknown`.

Data refreshes every 10 minutes by default (configurable under the integration's
Options, minimum 10 minutes).

## Install

**Home Assistant Marketplace (built into HA 2026.11+):** search for
"Trumore Connect" under Settings → Marketplace, install, restart, then add
the integration under Settings → Devices & Services.

**HACS (HA < 2026.11):** search for "Trumore Connect" under
HACS → Integrations and install it.

<details>
<summary>Manual / custom repository</summary>
Add this repository as a custom repository in the Marketplace (or HACS),
or copy `custom_components/trumore_connect/` into your Home Assistant `config/custom_components/`
directory, restart Home Assistant, then add the "Trumore Connect" integration.
</details>

## Notes

- Uses the same private cloud API the Trumore app talks to; there is no
  official public API. If TOGG changes the API or the sign-in flow, the
  integration may need an update — please open an issue.
- Credentials never leave the Home Assistant config entry storage.

## Disclaimer

This integration talks to the Trumore cloud **with your own Trumore
account**; account availability, the terms of the service and the accuracy
of the data reported by the vehicle are entirely on the TOGG/Trumore side.
The authors of this project are not responsible for your account, for the
service being changed, rate-limited or discontinued, or for any decisions
made based on the reported values. The software is provided "as is",
without warranty of any kind, as stated in the LICENSE.

## License

MIT — applies to the code in this repository only. The MIT license does not
grant any rights over the "TOGG" or "Trumore" names, logos or trademarks,
which remain the property of their owner; they are used here solely to
describe which service this integration talks to. The project's own icon is
original work created for this project and is covered by the same MIT terms.
