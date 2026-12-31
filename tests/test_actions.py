"""Tests for the actions used in automations."""

import pytest
import voluptuous as vol
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.minidsp_widg.const import DOMAIN


@pytest.fixture
async def entry(hass, widg):
    """Set up the integration."""
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "127.0.0.1"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.parametrize(
    ("action", "data", "settings"),  # preset, source, volume, mute; first 1, 1, 74, 1
    [
        ("volume_up", {}, [1, 1, 72, 1]),
        ("volume_down", {"step": 2.5}, [1, 1, 79, 1]),
        ("set_volume", {"volume": -40}, [1, 1, 80, 1]),
        ("mute", {}, [1, 1, 74, 1]),
        ("unmute", {}, [1, 1, 74, 0]),
        ("toggle_mute", {}, [1, 1, 74, 0]),
        ("choose_preset", {"preset": "4"}, [3, 1, 74, 1]),
        ("choose_input", {"input": "usb"}, [1, 2, 74, 1]),
    ],
)
async def test_actions(hass, widg, entry, action, data, settings) -> None:
    await hass.services.async_call(DOMAIN, action, data, blocking=True)
    assert widg.settings == settings
    volume = float(hass.states.get("number.minidsp_volume").state)
    assert volume == settings[2] / -2


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("volume_up", {"step": -1}),
        ("set_volume", {"volume": 3}),
        ("choose_preset", {"preset": 5}),
        ("choose_input", {"input": "hdmi"}),
    ],
)
async def test_wrong_values(hass, widg, entry, action, data) -> None:
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, action, data, blocking=True)
    assert widg.settings == [1, 1, 74, 1]


async def test_targets(hass, widg, entry) -> None:
    device = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0]
    for target in ({"device_id": device.id}, {"entity_id": "number.minidsp_volume"}):
        await hass.services.async_call(
            DOMAIN, "volume_up", {}, target=target, blocking=True
        )
    assert widg.settings == [1, 1, 70, 1]


async def test_wrong_targets(hass, widg, entry) -> None:
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "unmute", {}, target={"device_id": "other"}, blocking=True
        )
    other = MockConfigEntry(domain=DOMAIN, data={"host": "127.0.0.9"})
    other.add_to_hass(hass)
    with pytest.raises(ServiceValidationError):  # which of the two?
        await hass.services.async_call(DOMAIN, "unmute", {}, blocking=True)
    assert widg.settings[3] == 1


async def test_general_actions_for_the_whole_device(hass, entry) -> None:
    """Entities with a category are left out when the whole device is chosen."""
    registry = er.async_get(hass)
    hidden = {
        item.entity_id
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        if item.entity_category is not None
    }
    assert hidden == {
        "number.minidsp_volume",
        "select.minidsp_input",
        "select.minidsp_preset",
        "switch.minidsp_mute",
    }
