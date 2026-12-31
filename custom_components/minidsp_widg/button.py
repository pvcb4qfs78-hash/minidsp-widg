"""Remote control buttons."""

from collections.abc import Awaitable, Callable
from functools import partial

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import PRESET_COUNT, Status, WidgClient
from .coordinator import WidgConfigEntry, WidgCoordinator
from .entity import WidgEntity

PARALLEL_UPDATES = 0

VOLUME_STEP = 1.0  # dB for each press

type Action = Callable[[WidgClient], Awaitable[Status]]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WidgConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons."""
    actions: dict[str, Action] = {
        "volume_up": lambda client: client.step_volume(VOLUME_STEP),
        "volume_down": lambda client: client.step_volume(-VOLUME_STEP),
        "mute_toggle": lambda client: client.toggle_mute(),
    }
    for number in range(PRESET_COUNT):
        actions[f"preset_{number + 1}"] = partial(WidgClient.set_preset, preset=number)
    async_add_entities(
        WidgButton(entry.runtime_data, key, action) for key, action in actions.items()
    )


class WidgButton(WidgEntity, ButtonEntity):
    """One button of the remote."""

    # Without a category, "Press button" for the whole device would press them all.
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: WidgCoordinator, key: str, action: Action) -> None:
        """Set up the button."""
        super().__init__(coordinator, key)
        self._action = action

    async def async_press(self) -> None:
        """Send the command."""
        await self.coordinator.async_change(self._action(self.coordinator.client))
