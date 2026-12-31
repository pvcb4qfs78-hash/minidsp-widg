"""Master volume."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import MAX_VOLUME, MIN_VOLUME
from .coordinator import WidgConfigEntry, WidgCoordinator
from .entity import WidgEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WidgConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the volume control."""
    async_add_entities([VolumeNumber(entry.runtime_data)])


class VolumeNumber(WidgEntity, NumberEntity):
    """Master volume in dB."""

    # Hides the unclear "Number" actions for the whole device. The integration's own
    # actions take their place.
    _attr_entity_category = EntityCategory.CONFIG

    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = MIN_VOLUME
    _attr_native_max_value = MAX_VOLUME
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS

    def __init__(self, coordinator: WidgCoordinator) -> None:
        """Set up the volume control."""
        super().__init__(coordinator, "volume")

    @property
    def native_value(self) -> float:
        """Return the current volume."""
        return self.coordinator.data.volume

    async def async_set_native_value(self, value: float) -> None:
        """Change the volume."""
        await self.coordinator.async_change(self.coordinator.client.set_volume(value))
