"""Remote A/C switch for the Trumore integration."""
from __future__ import annotations

import asyncio
import logging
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

_LOGGER = logging.getLogger(__name__)

# the backend only accepts a new climate start ~10 minutes after the last
# climate command, so the assumed-ON window must survive one full retry
# cycle (check at +10 min, resend, confirm by +~21 min).
_ON_WINDOW = 1300
_OFF_WINDOW = 300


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
        data = self.coordinator.data or {}
        target = (
            self.coordinator.climate_pending_target
            or data.get("climate_target")
            or 22.0
        )
        self._begin(ACTION_START, float(target))
        try:
            await self.coordinator.async_send_climate(
                ACTION_START, float(target), retry=False
            )
        except Exception:
            _LOGGER.debug("climate start send failed; reconcile will retry")
        # The backend runs one command at a time: give the vehicle a long
        # quiet window, resend at most once, then drop the assumed state.
        self.hass.async_create_task(
            self._reconcile(ACTION_START, float(target), 600, 1)
        )

    async def async_turn_off(self, **kwargs: object) -> None:
        data = self.coordinator.data or {}
        target = (
            self.coordinator.climate_pending_target
            or data.get("climate_target")
            or 22.0
        )
        self._begin(ACTION_STOP, float(target))
        try:
            await self.coordinator.async_send_climate(
                ACTION_STOP, float(target), retry=False
            )
        except Exception:
            _LOGGER.debug("climate stop send failed; reconcile will retry")
        self.hass.async_create_task(
            self._reconcile(ACTION_STOP, float(target), 60, 1)
        )

    def _begin(self, action: int, target: float) -> None:
        self._assumed = action == ACTION_START
        self._assumed_until = time.monotonic() + (
            _ON_WINDOW if action == ACTION_START else _OFF_WINDOW
        )
        self.async_write_ha_state()

    def _abort(self) -> None:
        self._assumed = None
        self.async_write_ha_state()

    async def _reconcile(
        self, action: int, target: float, delay: float, attempts: int
    ) -> None:
        """Confirm the command; resend once if it was rejected.

        Starts use a 600 s cadence: the backend rejects a new start until
        ~10 minutes after the previous climate command (live-vehicle
        tested 2026-12-16).
        """
        await asyncio.sleep(delay)
        await self.coordinator.async_request_refresh()
        actual = (self.coordinator.data or {}).get("climate_active")
        want = action == ACTION_START
        if actual == want:
            self._assumed = None
            self.async_write_ha_state()
            return
        if attempts > 0:
            try:
                await self.coordinator.async_send_climate(
                    action, target, retry=False
                )
            except Exception:
                pass
            await self._reconcile(action, target, delay, attempts - 1)
            return
        self._assumed = None
        self.async_write_ha_state()
