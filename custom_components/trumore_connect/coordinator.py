"""DataUpdateCoordinator for Trumore."""
from __future__ import annotations

from datetime import timedelta
import asyncio
import logging
from functools import partial

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_MODEL,
    CONF_SCAN_INTERVAL,
    CONF_VIN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    USER_AGENT,
)
from .remote_control import TrumoreRemoteControl, TrumoreRemoteControlError
from .trumore_api import TrumoreApiError, TrumoreAuthError, TrumoreClient

_LOGGER = logging.getLogger(__name__)

type TrumoreConfigEntry = ConfigEntry[TrumoreCoordinator]


def scan_interval_minutes(entry: TrumoreConfigEntry) -> int:
    return max(
        MIN_SCAN_INTERVAL,
        int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
    )


class TrumoreCoordinator(DataUpdateCoordinator[dict]):
    """Poll the Trumore cloud for vehicle telemetry."""

    config_entry: TrumoreConfigEntry

    def __init__(self, hass: HomeAssistant, entry: TrumoreConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=scan_interval_minutes(entry)),
        )
        session: aiohttp.ClientSession = async_get_clientsession(hass)
        self.client = TrumoreClient(session, entry.data["username"], entry.data["password"])
        # A/C target staged by the number entity, sent with the next start
        self.climate_pending_target: float | None = None
        state = entry.data.get("token_state")
        if state:
            self.client.load_token_state(state)

    async def _async_update_data(self) -> dict:
        try:
            info = await self.client.vehicle_info(self.config_entry.data[CONF_VIN])
        except TrumoreAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TrumoreApiError as err:
            raise UpdateFailed(str(err)) from err

        # persist rotated tokens so restarts don't force a fresh login
        state = self.client.token_state()
        if state != self.config_entry.data.get("token_state"):
            new_data = {**self.config_entry.data, "token_state": state}
            self.hass.config_entries.async_update_entry(self.config_entry, data=new_data)
        data = self.client.extract(info)
        await self._async_climate_status(data)
        return data

    async def _async_climate_status(self, data: dict) -> None:
        """Merge remote A/C state; failures leave the rest of the data intact."""
        try:
            remote = TrumoreRemoteControl(
                self.client.access_token or "", self.client.device_id()
            )
            status = await self.hass.async_add_executor_job(
                partial(remote.get_status, self.config_entry.data[CONF_VIN])
            )
            data["climate_active"] = status.get("active")
            data["climate_target"] = status.get("target_c")
        except Exception as err:  # noqa: BLE001  (keep telemetry alive)
            _LOGGER.debug("climate status unavailable: %s", err)
            data["climate_active"] = None
            data["climate_target"] = None

    async def async_send_climate(self, action: int, target_c: float) -> None:
        """Start (1) / stop (0) the remote A/C with a target temperature.

        A deeply sleeping vehicle drops the first command; the switch's
        reconcile task resends like the app does until the status confirms.
        """
        await self.client.ensure_auth()
        remote = TrumoreRemoteControl(
            self.client.access_token or "", self.client.device_id()
        )
        vin = self.config_entry.data[CONF_VIN]
        try:
            await self.hass.async_add_executor_job(
                partial(remote.set_climate, vin, action, target_c)
            )
        except TrumoreRemoteControlError as err:
            raise UpdateFailed(f"climate command failed: {err}") from err

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
