"""Device tracker platform for Trumore."""
from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MODEL, CONF_VIN, DOMAIN
from .coordinator import TrumoreConfigEntry, TrumoreCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TrumoreConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([TrumorePosition(entry.runtime_data, entry)])


class TrumorePosition(RestoreEntity, CoordinatorEntity[TrumoreCoordinator], TrackerEntity):
    _attr_has_entity_name = True
    _attr_name = "Position"
    _attr_source_type = SourceType.GPS

    def __init__(self, coordinator: TrumoreCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._last_lat: float | None = None
        self._last_lon: float | None = None
        self._attr_unique_id = f"{entry.entry_id}-position"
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
        if last is not None and last.attributes:
            lat = last.attributes.get("latitude")
            lon = last.attributes.get("longitude")
            if isinstance(lat, float) and isinstance(lon, float):
                self._last_lat, self._last_lon = lat, lon

    @property
    def latitude(self):
        lat = (self.coordinator.data or {}).get("latitude")
        if lat is not None:
            self._last_lat = lat
        return self._last_lat

    @property
    def longitude(self):
        lon = (self.coordinator.data or {}).get("longitude")
        if lon is not None:
            self._last_lon = lon
        return self._last_lon
