"""Target temperature control for the Trumore remote A/C.

The climate service has no standalone "set temperature": the value travels
inside a start command. Like the app, changing the value while the A/C runs
is not sent anywhere — it is stored and applied on the next start.
"""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MODEL, CONF_VIN, DOMAIN
from .coordinator import TrumoreConfigEntry, TrumoreCoordinator

# observed in the Trumore app; the car clamps values outside this band
MIN_TARGET = 16.0
MAX_TARGET = 28.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrumoreConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([TrumoreClimateTarget(entry.runtime_data, entry)])


class TrumoreClimateTarget(CoordinatorEntity[TrumoreCoordinator], NumberEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "climate_temperature"
    _attr_icon = "mdi:thermostat"
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = MIN_TARGET
    _attr_native_max_value = MAX_TARGET
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX

    def __init__(
        self, coordinator: TrumoreCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}-climate-target"
        vin = entry.data[CONF_VIN]
        model = entry.data.get(CONF_MODEL, "Togg")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vin)},
            name=model,
            manufacturer="TOGG",
            model=model,
            serial_number=vin,
        )

    @property
    def native_value(self) -> float | None:
        pending = self.coordinator.climate_pending_target
        if pending is not None:
            return pending
        value = (self.coordinator.data or {}).get("climate_target")
        return float(value) if value is not None else None

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    async def async_set_native_value(self, value: float) -> None:
        value = max(MIN_TARGET, min(MAX_TARGET, value))
        # stored only; the switch sends it with the next start command
        self.coordinator.climate_pending_target = value
        self.async_write_ha_state()
