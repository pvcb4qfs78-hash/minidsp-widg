"""Source and preset."""

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import PRESET_COUNT, SOURCES
from .coordinator import WidgConfigEntry, WidgCoordinator
from .entity import WidgEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WidgConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the source and preset controls."""
    async_add_entities(
        [SourceSelect(entry.runtime_data), PresetSelect(entry.runtime_data)]
    )


class WidgSelect(WidgEntity, SelectEntity):
    """A list to choose from."""

    # Hides the unclear "Select" actions for the whole device. The integration's own
    # actions take their place.
    _attr_entity_category = EntityCategory.CONFIG


class SourceSelect(WidgSelect):
    """The active input."""

    _attr_options = list(SOURCES)

    def __init__(self, coordinator: WidgCoordinator) -> None:
        """Set up the source control."""
        super().__init__(coordinator, "source")

    @property
    def current_option(self) -> str | None:
        """Return the active source, or None if the number is not known."""
        source = self.coordinator.data.source
        return SOURCES[source] if source < len(SOURCES) else None

    async def async_select_option(self, option: str) -> None:
        """Change the source."""
        await self.coordinator.async_change(
            self.coordinator.client.set_source(SOURCES.index(option))
        )


class PresetSelect(WidgSelect):
    """The active preset, numbered from 1 as in the miniDSP app."""

    _attr_options = [str(number + 1) for number in range(PRESET_COUNT)]

    def __init__(self, coordinator: WidgCoordinator) -> None:
        """Set up the preset control."""
        super().__init__(coordinator, "preset")

    @property
    def current_option(self) -> str | None:
        """Return the active preset, or None if the number is not known."""
        preset = self.coordinator.data.preset
        return str(preset + 1) if preset < PRESET_COUNT else None

    async def async_select_option(self, option: str) -> None:
        """Change the preset."""
        await self.coordinator.async_change(
            self.coordinator.client.set_preset(int(option) - 1)
        )
