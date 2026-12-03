"""Config flow for Trumore (Togg) integration."""
from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    SelectSelector,
    SelectSelectorConfig,
    SelectOptionDict,
)

from .const import (
    CONF_MODEL,
    CONF_SCAN_INTERVAL,
    CONF_VIN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    USER_AGENT,
)
from .coordinator import TrumoreConfigEntry
from .trumore_api import TrumoreApiError, TrumoreAuthError, TrumoreClient

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required("username"): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
        vol.Required("password"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    }
)


class TrumoreOptionsFlow(OptionsFlow):
    """Handle polling-interval options for a Trumore entry."""

    def __init__(self, entry: TrumoreConfigEntry) -> None:
        self._entry = entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            minutes = int(user_input[CONF_SCAN_INTERVAL])
            if minutes < MIN_SCAN_INTERVAL:
                errors[CONF_SCAN_INTERVAL] = "interval_too_small"
            else:
                return self.async_create_entry(
                    title="", data={**self._entry.options, CONF_SCAN_INTERVAL: minutes}
                )
        current = int(self._entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        step=1,
                        mode="box",
                        unit_of_measurement="min",
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)


class TrumoreConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Trumore."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> TrumoreOptionsFlow:
        return TrumoreOptionsFlow(config_entry)  # type: ignore[arg-type]

    def __init__(self) -> None:
        self._pending: dict[str, Any] = {}
        self._vehicles: list[dict[str, Any]] = []
        self._reauth_entry: ConfigEntry | None = None

    async def _validate(self, username: str, password: str) -> TrumoreClient:
        session = async_get_clientsession(self.hass)
        client = TrumoreClient(session, username, password)
        await client.ensure_auth()
        return client

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                client = await self._validate(user_input["username"], user_input["password"])
                self._vehicles = [
                    v for v in await client.vehicles() if v.get("isActive") and not v.get("isDeleted")
                ]
            except TrumoreAuthError:
                errors["base"] = "invalid_auth"
            except (TrumoreApiError, aiohttp.ClientError):
                errors["base"] = "cannot_connect"
            else:
                if not self._vehicles:
                    errors["base"] = "no_vehicle"
                else:
                    self._pending = dict(user_input)
                    await self.async_set_unique_id(user_input["username"])
                    self._abort_if_unique_id_configured()
                    if len(self._vehicles) == 1:
                        return self._create_entry(self._vehicles[0])
                    return await self.async_step_select_vehicle()
        return self.async_show_form(step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors)

    async def async_step_select_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            vehicle = next(v for v in self._vehicles if v.get("vinNumber") == user_input["vin"])
            return self._create_entry(vehicle)
        options = [
            SelectOptionDict(value=v["vinNumber"], label=f"{v.get('name', 'Togg')} · {v.get('plateNumber', v['vinNumber'])}")
            for v in self._vehicles
        ]
        schema = vol.Schema(
            {vol.Required("vin"): SelectSelector(SelectSelectorConfig(options=options))}
        )
        return self.async_show_form(step_id="select_vehicle", data_schema=schema)

    def _create_entry(self, vehicle: dict[str, Any]) -> ConfigFlowResult:
        model = (vehicle.get("name") or "Togg").strip()
        return self.async_create_entry(
            title=model,
            data={
                "username": self._pending["username"],
                "password": self._pending["password"],
                CONF_VIN: vehicle["vinNumber"],
                CONF_MODEL: model,
            },
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._reauth_entry is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self._validate(self._reauth_entry.data["username"], user_input["password"])
            except TrumoreAuthError:
                errors["base"] = "invalid_auth"
            except (TrumoreApiError, aiohttp.ClientError):
                errors["base"] = "cannot_connect"
            else:
                new_data = {
                    **self._reauth_entry.data,
                    "password": user_input["password"],
                    "token_state": None,
                }
                self.hass.config_entries.async_update_entry(self._reauth_entry, data=new_data)
                self.hass.async_create_task(
                    self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                )
                return self.async_abort(reason="reauth_successful")
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required("password"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}),
            errors=errors,
        )
