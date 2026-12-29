"""The miniDSP WI-DG integration."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import WidgConfigEntry, WidgCoordinator

PLATFORMS = [Platform.BUTTON, Platform.NUMBER, Platform.SELECT, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: WidgConfigEntry) -> bool:
    """Set up a miniDSP from a config entry."""
    coordinator = WidgCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WidgConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
