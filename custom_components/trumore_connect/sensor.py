"""Sensor platform for Trumore."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EntityCategory,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MODEL, CONF_VIN, DOMAIN
from .coordinator import TrumoreConfigEntry, TrumoreCoordinator


@dataclass(frozen=True, kw_only=True)
class TrumoreSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    # when the API returns a sentinel/None, hold the last valid value instead
    keep_last: bool = True
    # shown when no value was ever received (fresh install) — keeps the entity
    # readable instead of "unknown" for coordinates that legitimately start at 0
    default: Any = None
    # optional side attributes shown in the entity details (not the dashboard)
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


SENSORS: tuple[TrumoreSensorDescription, ...] = (
    TrumoreSensorDescription(
        key="soc",
        translation_key="battery",
        native_unit_of_measurement="%",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("soc"),
    ),
    TrumoreSensorDescription(
        key="est_range",
        translation_key="range",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("est_range"),
        keep_last=True,
    ),
    TrumoreSensorDescription(
        key="energy_kwh",
        translation_key="battery_energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("energy_kwh"),
    ),
    TrumoreSensorDescription(
        key="updated_on",
        translation_key="data_timestamp",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.get("updated_on"),
    ),
    *(
        TrumoreSensorDescription(
            key=f"tpms_{api_key}",
            translation_key=f"tire_pressure_{corner}",
            native_unit_of_measurement=UnitOfPressure.PSI,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=(lambda d, k=f"tpms_{api_key}": d.get(k)),
        )
        for api_key, corner in (
            ("frontLeft", "front_left"),
            ("frontRight", "front_right"),
            ("rearLeft", "rear_left"),
            ("rearRight", "rear_right"),
        )
    ),
    TrumoreSensorDescription(
        key="odometer_km",
        translation_key="odometer",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.get("odometer_km"),
    ),
    TrumoreSensorDescription(
        key="outside_temp",
        translation_key="outside_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("outside_temp"),
    ),
    TrumoreSensorDescription(
        key="inside_temp",
        translation_key="inside_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("inside_temp"),
    ),
    TrumoreSensorDescription(
        key="battery_12v",
        translation_key="battery_12v",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        # Deliberately WITHOUT device_class="battery": the frontend picks the
        # device battery badge from the first sensor whose device_class is
        # battery (entity category is not consulted — see findBatteryEntity in
        # home-assistant/frontend), so the traction battery must be the only
        # battery-class sensor on the device. A car battery icon is set
        # explicitly instead.
        icon="mdi:car-battery",
        value_fn=lambda d: d.get("battery_12v"),
    ),
    TrumoreSensorDescription(
        key="latitude",
        translation_key="latitude",
        native_unit_of_measurement="°",
        suggested_display_precision=6,
        icon="mdi:map-marker-radius",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("latitude"),
        default=0.0,
    ),
    TrumoreSensorDescription(
        key="longitude",
        translation_key="longitude",
        native_unit_of_measurement="°",
        suggested_display_precision=6,
        icon="mdi:map-marker-radius",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("longitude"),
        default=0.0,
    ),
    TrumoreSensorDescription(
        key="last_trip_km",
        translation_key="last_trip_distance",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("last_trip_km"),
    ),
    TrumoreSensorDescription(
        key="last_trip_minutes",
        translation_key="last_trip_duration",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("last_trip_minutes"),
    ),
    TrumoreSensorDescription(
        key="last_trip_consumption",
        translation_key="last_trip_average_consumption",
        native_unit_of_measurement=f"{UnitOfEnergy.KILO_WATT_HOUR}/100km",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("last_trip_consumption"),
    ),
    TrumoreSensorDescription(
        key="last_trip_time",
        translation_key="last_trip_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.get("last_trip_time"),
    ),
    TrumoreSensorDescription(
        key="last_trip_avg_speed",
        translation_key="last_trip_average_speed",
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        device_class=SensorDeviceClass.SPEED,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("last_trip_avg_speed"),
    ),
    TrumoreSensorDescription(
        key="trip_since_reset_km",
        translation_key="trip_since_reset_distance",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.get("trip_since_reset_km"),
    ),
    TrumoreSensorDescription(
        key="trip_since_reset_minutes",
        translation_key="trip_since_reset_duration",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.get("trip_since_reset_minutes"),
    ),
    TrumoreSensorDescription(
        key="trip_since_reset_consumption",
        translation_key="trip_since_reset_average_consumption",
        native_unit_of_measurement=f"{UnitOfEnergy.KILO_WATT_HOUR}/100km",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("trip_since_reset_consumption"),
    ),
    TrumoreSensorDescription(
        key="trip_since_reset_avg_speed",
        translation_key="trip_since_reset_average_speed",
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        device_class=SensorDeviceClass.SPEED,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("trip_since_reset_avg_speed"),
    ),
    TrumoreSensorDescription(
        key="drive_mode",
        translation_key="drive_mode",
        icon="mdi:steering",
        value_fn=lambda d: d.get("drive_mode"),
    ),
    TrumoreSensorDescription(
        key="software_version",
        translation_key="software_version",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("software_version"),
        attrs_fn=lambda d: {
            "updated_on": d.get("software_updated_on"),
        },
    ),
    TrumoreSensorDescription(
        key="warranty_end",
        translation_key="warranty_end",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:shield-check",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("warranty_end"),
        attrs_fn=lambda d: {
            "start": d.get("warranty_start"),
            "status": d.get("warranty_status"),
            "mileage_limit_km": d.get("warranty_km_limit"),
        },
    ),
    TrumoreSensorDescription(
        key="battery_warranty_end",
        translation_key="battery_warranty_end",
        device_class=SensorDeviceClass.DATE,
        icon="mdi:battery-heart-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.get("battery_warranty_end"),
        attrs_fn=lambda d: {
            "start": d.get("battery_warranty_start"),
            "status": d.get("battery_warranty_status"),
            "mileage_limit_km": d.get("battery_warranty_km_limit"),
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrumoreConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        TrumoreSensor(coordinator, description, entry) for description in SENSORS
    )


class TrumoreSensor(RestoreEntity, CoordinatorEntity[TrumoreCoordinator], SensorEntity):
    entity_description: TrumoreSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TrumoreCoordinator,
        description: TrumoreSensorDescription,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._last_valid: Any = None
        self._attr_unique_id = f"{entry.entry_id}-{description.key}"
        vin = entry.data[CONF_VIN]
        model = entry.data.get(CONF_MODEL, "Togg")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vin)},
            name=model,
            manufacturer="TOGG",
            model=model,
            serial_number=vin,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.entity_description.keep_last:
            last = await self.async_get_last_state()
            if last is not None and last.state not in (None, "unknown", "unavailable"):
                if self.entity_description.device_class == SensorDeviceClass.TIMESTAMP:
                    from homeassistant.util import dt as dt_util

                    self._last_valid = dt_util.parse_datetime(last.state)
                elif self.entity_description.device_class == SensorDeviceClass.DATE:
                    from homeassistant.util import dt as dt_util

                    self._last_valid = dt_util.parse_date(last.state)
                else:
                    try:
                        self._last_valid = float(last.state)
                    except ValueError:
                        # plain text states (e.g. drive mode) are kept as-is
                        if self.entity_description.native_unit_of_measurement is None:
                            self._last_valid = last.state

    @property
    def native_value(self):
        if self.coordinator.data is None:
            return None
        value = self.entity_description.value_fn(self.coordinator.data)
        if self.entity_description.device_class == SensorDeviceClass.TIMESTAMP and isinstance(value, str):
            from homeassistant.util import dt as dt_util

            return dt_util.parse_datetime(value)
        if self.entity_description.device_class == SensorDeviceClass.DATE and isinstance(value, str):
            from homeassistant.util import dt as dt_util

            return dt_util.parse_date(value[:10])
        if value is not None:
            self._last_valid = value
        elif self.entity_description.keep_last and self._last_valid is not None:
            return self._last_valid
        elif self.entity_description.default is not None:
            return self.entity_description.default
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None or self.coordinator.data is None:
            return None
        return {k: v for k, v in self.entity_description.attrs_fn(self.coordinator.data).items() if v}
