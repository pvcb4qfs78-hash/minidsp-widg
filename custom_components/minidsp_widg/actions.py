"""Actions for automations and scripts."""

from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_extract_config_entry_ids

from .client import MAX_VOLUME, MIN_VOLUME, PRESET_COUNT, SOURCES, Status, WidgClient
from .const import DOMAIN
from .coordinator import WidgCoordinator

CONF_STEP = "step"

STEP = {
    vol.Optional(CONF_STEP, default=1.0): vol.All(
        vol.Coerce(float), vol.Range(min=0.5, max=20)
    )
}

type Action = Callable[[WidgClient, dict[str, Any]], Awaitable[Status]]

ACTIONS: dict[str, tuple[dict[vol.Marker, Any], Action]] = {
    "volume_up": (STEP, lambda client, data: client.step_volume(data[CONF_STEP])),
    "volume_down": (STEP, lambda client, data: client.step_volume(-data[CONF_STEP])),
    "set_volume": (
        {
            vol.Required("volume"): vol.All(
                vol.Coerce(float), vol.Range(min=MIN_VOLUME, max=MAX_VOLUME)
            )
        },
        lambda client, data: client.set_volume(data["volume"]),
    ),
    "mute": ({}, lambda client, data: client.set_mute(True)),
    "unmute": ({}, lambda client, data: client.set_mute(False)),
    "toggle_mute": ({}, lambda client, data: client.toggle_mute()),
    "choose_preset": (
        {
            vol.Required("preset"): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=PRESET_COUNT)
            )
        },
        lambda client, data: client.set_preset(data["preset"] - 1),
    ),
    "choose_source": (
        {vol.Required("source"): vol.In(SOURCES)},
        lambda client, data: client.set_source(SOURCES.index(data["source"])),
    ),
}


async def _find_coordinators(call: ServiceCall) -> list[WidgCoordinator]:
    """Return the targeted miniDSPs, or the only one if there is no target."""
    entries = call.hass.config_entries.async_entries(DOMAIN)
    if any(key in call.data for key in cv.ENTITY_SERVICE_FIELDS):
        try:
            extract = async_extract_config_entry_ids(call)
        except TypeError:  # older Home Assistant versions
            extract = async_extract_config_entry_ids(call.hass, call)
        targets = await extract
        entries = [entry for entry in entries if entry.entry_id in targets]
    elif len(entries) > 1:
        raise ServiceValidationError("There are several miniDSPs, so choose one")
    if not entries:
        raise ServiceValidationError("No miniDSP was found for this action")
    if any(entry.state is not ConfigEntryState.LOADED for entry in entries):
        raise ServiceValidationError("The miniDSP is not connected")
    return [entry.runtime_data for entry in entries]


@callback
def async_setup_actions(hass: HomeAssistant) -> None:
    """Register the actions."""

    async def handle(call: ServiceCall) -> None:
        action = ACTIONS[call.service][1]
        for coordinator in await _find_coordinators(call):
            await coordinator.async_change(action(coordinator.client, dict(call.data)))

    for name, (fields, _) in ACTIONS.items():
        hass.services.async_register(
            DOMAIN,
            name,
            handle,
            vol.Schema({**fields, **cv.ENTITY_SERVICE_FIELDS}),
        )
