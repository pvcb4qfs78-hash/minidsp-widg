"""Shared entity code."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import WidgCoordinator


class WidgEntity(CoordinatorEntity[WidgCoordinator]):
    """An entity that belongs to the miniDSP."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: WidgCoordinator, key: str) -> None:
        """Set the name, unique id and device."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="miniDSP",
            manufacturer="miniDSP",
            model="2x4 HD",
            sw_version=coordinator.firmware,
        )
