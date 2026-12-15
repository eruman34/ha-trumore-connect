"""Target temperature control for the Trumore remote A/C."""
from __future__ import annotations

import asyncio

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MODEL, CONF_VIN, DOMAIN
from .coordinator import TrumoreConfigEntry, TrumoreCoordinator
from .remote_control import ACTION_START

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
        self._last: float | None = None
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
        value = (self.coordinator.data or {}).get("climate_target")
        if value is not None:
            self._last = float(value)
        return self._last

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    async def async_set_native_value(self, value: float) -> None:
        # the climate service has no standalone "set temperature": the value
        # travels with a start command, which also refreshes the 15-minute run
        # window when the A/C is already active
        value = max(MIN_TARGET, min(MAX_TARGET, value))
        await self.coordinator.async_send_climate(ACTION_START, value)
        self._last = value
        self.hass.async_create_task(self._reconcile())

    async def _reconcile(self) -> None:
        await asyncio.sleep(45)
        await self.coordinator.async_request_refresh()
