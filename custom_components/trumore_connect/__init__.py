"""The Trumore (Togg) integration."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import TrumoreConfigEntry, TrumoreCoordinator, scan_interval_minutes

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.SWITCH,
    Platform.NUMBER,
]

type TrumoreEntry = TrumoreConfigEntry


async def async_setup_entry(hass: HomeAssistant, entry: TrumoreConfigEntry) -> bool:
    """Set up Trumore from a config entry."""
    coordinator = TrumoreCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # apply interval changes from the options dialog without a reload
    async def _options_updated(_: HomeAssistant, updated: TrumoreConfigEntry) -> None:
        coordinator.update_interval = timedelta(minutes=scan_interval_minutes(updated))

    entry.async_on_unload(entry.add_update_listener(_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TrumoreConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        entry.runtime_data = None
    return unloaded
