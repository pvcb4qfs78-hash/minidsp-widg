"""Master mute."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import WidgConfigEntry, WidgCoordinator
from .entity import WidgEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WidgConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the mute control."""
    async_add_entities([MuteSwitch(entry.runtime_data)])


class MuteSwitch(WidgEntity, SwitchEntity):
    """On means muted."""

    # Hides the unclear "Switch" actions for the whole device. The integration's own
    # mute actions take their place.
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: WidgCoordinator) -> None:
        """Set up the mute control."""
        super().__init__(coordinator, "mute")

    @property
    def is_on(self) -> bool:
        """Return whether the miniDSP is muted."""
        return self.coordinator.data.mute

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Mute."""
        await self.coordinator.async_change(self.coordinator.client.set_mute(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Unmute."""
        await self.coordinator.async_change(self.coordinator.client.set_mute(False))
