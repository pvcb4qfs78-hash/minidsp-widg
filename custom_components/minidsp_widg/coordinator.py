"""Regular status updates from the miniDSP."""

import logging
from collections.abc import Awaitable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import Status, WidgClient, WidgError
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type WidgConfigEntry = ConfigEntry[WidgCoordinator]


class WidgCoordinator(DataUpdateCoordinator[Status]):
    """Poll the miniDSP and share the result with all entities."""

    config_entry: WidgConfigEntry
    firmware: str

    def __init__(self, hass: HomeAssistant, entry: WidgConfigEntry) -> None:
        """Set up polling."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = WidgClient(entry.data[CONF_HOST])

    async def _async_setup(self) -> None:
        try:
            self.firmware = await self.client.identify()
        except WidgError as err:
            raise UpdateFailed(str(err)) from err

    async def _async_update_data(self) -> Status:
        try:
            return await self.client.get_status()
        except WidgError as err:
            raise UpdateFailed(str(err)) from err

    async def async_change(self, change: Awaitable[Status]) -> None:
        """Run a change and show the status that the miniDSP reports after it."""
        try:
            status = await change
        except WidgError as err:
            raise HomeAssistantError(str(err)) from err
        self.async_set_updated_data(status)
