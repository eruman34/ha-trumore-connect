"""Remote A/C switch for the Trumore integration."""
from __future__ import annotations

import asyncio
import time

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MODEL, CONF_VIN, DOMAIN
from .coordinator import TrumoreConfigEntry, TrumoreCoordinator
from .remote_control import ACTION_START, ACTION_STOP

# the car can take several minutes to report a start; hold the assumed state
# for that long before the real status overrides it
_ON_WINDOW = 300
_OFF_WINDOW = 120


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrumoreConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([TrumoreClimateSwitch(entry.runtime_data, entry)])


class TrumoreClimateSwitch(
    CoordinatorEntity[TrumoreCoordinator], SwitchEntity
):
    _attr_has_entity_name = True
    _attr_translation_key = "climate_control"
    _attr_icon = "mdi:air-conditioner"

    def __init__(
        self, coordinator: TrumoreCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}-climate"
        self._assumed: bool | None = None
        self._assumed_until = 0.0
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
    def is_on(self) -> bool | None:
        if self._assumed is not None and time.monotonic() < self._assumed_until:
            return self._assumed
        return (self.coordinator.data or {}).get("climate_active")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    async def async_turn_on(self, **kwargs: object) -> None:
        target = (self.coordinator.data or {}).get("climate_target") or 22.0
        # claim the state BEFORE the slow gRPC call so the UI never bounces
        self._assumed = True
        self._assumed_until = time.monotonic() + _ON_WINDOW
        self.async_write_ha_state()
        try:
            await self.coordinator.async_send_climate(ACTION_START, float(target))
        except Exception:
            self._assumed = None
            self.async_write_ha_state()
            raise
        # the vehicle reflects the start in up to ~4 minutes
        self.hass.async_create_task(self._reconcile(300))

    async def async_turn_off(self, **kwargs: object) -> None:
        target = (self.coordinator.data or {}).get("climate_target") or 22.0
        self._assumed = False
        self._assumed_until = time.monotonic() + _OFF_WINDOW
        self.async_write_ha_state()
        try:
            await self.coordinator.async_send_climate(ACTION_STOP, float(target))
        except Exception:
            self._assumed = None
            self.async_write_ha_state()
            raise
        self.hass.async_create_task(self._reconcile(60))

    async def _reconcile(self, delay: float) -> None:
        await asyncio.sleep(delay)
        self._assumed = None
        await self.coordinator.async_request_refresh()
