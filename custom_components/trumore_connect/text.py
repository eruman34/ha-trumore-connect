"""Text platform for Trumore (drive mode)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.text import TextEntity, TextEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MODEL, CONF_VIN, DOMAIN
from .coordinator import TrumoreConfigEntry, TrumoreCoordinator


@dataclass(frozen=True, kw_only=True)
class TrumoreTextDescription(TextEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]


TEXTS: tuple[TrumoreTextDescription, ...] = (
    TrumoreTextDescription(
        key="drive_mode",
        translation_key="drive_mode",
        value_fn=lambda d: d.get("drive_mode"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrumoreConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        TrumoreText(coordinator, description, entry) for description in TEXTS
    )


class TrumoreText(RestoreEntity, CoordinatorEntity[TrumoreCoordinator], TextEntity):
    entity_description: TrumoreTextDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TrumoreCoordinator,
        description: TrumoreTextDescription,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._last_valid: str | None = None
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
        last = await self.async_get_last_state()
        if last is not None and last.state not in (None, "unknown", "unavailable"):
            self._last_valid = last.state

    @property
    def native_value(self) -> str | None:
        if self.coordinator.data is None:
            return self._last_valid
        value = self.entity_description.value_fn(self.coordinator.data)
        if value is not None:
            self._last_valid = str(value)
        return self._last_valid

    async def async_set_value(self, value: str) -> None:
        pass  # read-only mirror of the vehicle state
