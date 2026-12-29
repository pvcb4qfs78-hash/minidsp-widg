"""Tests inside Home Assistant."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.minidsp_widg import discovery
from custom_components.minidsp_widg.const import DOMAIN, SCAN_INTERVAL
from custom_components.minidsp_widg.discovery import SearchResult

DATA = {"host": "127.0.0.1"}


@pytest.fixture
async def entry(hass, widg):
    """Set up the integration."""
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, title="miniDSP 2x4 HD")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def states(hass) -> dict[str, str]:
    return {
        state.entity_id: state.state
        for state in hass.states.async_all()
        if state.domain != "button"
    }


async def poll(hass) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL * 2)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_states(hass, entry) -> None:
    assert states(hass) == {
        "number.minidsp_volume": "-37.0",
        "switch.minidsp_mute": "on",
        "select.minidsp_source": "toslink",
        "select.minidsp_preset": "2",
    }


@pytest.mark.parametrize(
    ("domain", "service", "entity", "data", "state"),
    [
        ("number", "set_value", "volume", {"value": -20.5}, "-20.5"),
        ("switch", "turn_off", "mute", {}, "off"),
        ("select", "select_option", "source", {"option": "usb"}, "usb"),
        ("select", "select_option", "preset", {"option": "4"}, "4"),
    ],
)
async def test_controls(hass, entry, domain, service, entity, data, state) -> None:
    entity_id = f"{domain}.minidsp_{entity}"
    await hass.services.async_call(
        domain, service, {"entity_id": entity_id, **data}, blocking=True
    )
    assert hass.states.get(entity_id).state == state


@pytest.mark.parametrize(
    ("button", "entity_id", "state"),
    [
        ("volume_up", "number.minidsp_volume", "-36.0"),
        ("volume_down", "number.minidsp_volume", "-38.0"),
        ("mute_toggle", "switch.minidsp_mute", "off"),
        ("preset_1", "select.minidsp_preset", "1"),
        ("preset_4", "select.minidsp_preset", "4"),
    ],
)
async def test_remote_buttons(hass, entry, button, entity_id, state) -> None:
    assert len(hass.states.async_all("button")) == 7
    await hass.services.async_call(
        "button", "press", {"entity_id": f"button.minidsp_{button}"}, blocking=True
    )
    assert hass.states.get(entity_id).state == state


async def test_failed_change(hass, widg, entry) -> None:
    widg.ignore_changes = True
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": "switch.minidsp_mute"}, blocking=True
        )
    assert hass.states.get("switch.minidsp_mute").state == "on"


async def test_polling(hass, widg, entry) -> None:
    widg.settings = [0, 0, 0, 0]
    await poll(hass)
    assert set(states(hass).values()) == {"0.0", "off", "analog", "1"}
    widg.silent = True
    await poll(hass)
    assert set(states(hass).values()) == {"unavailable"}
    widg.silent = False
    await poll(hass)
    assert "unavailable" not in states(hass).values()


async def test_unload_and_offline_start(hass, widg, entry) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    widg.silent = True
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


def found(widgs: dict[str, str]):
    """Pretend that these WI-DGs were found."""
    return patch(
        "custom_components.minidsp_widg.config_flow.async_discover",
        return_value=SearchResult(widgs, 254, ["192.168.1.10"]),
    )


async def start(hass, widgs: dict[str, str]):
    with found(widgs):
        return await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )


async def test_ui_found(hass, widg) -> None:
    flow = await start(hass, {"127.0.0.1": "Living room", "127.0.0.2": ""})
    assert flow["step_id"] == "pick"
    (key, field), *_ = flow["data_schema"].schema.items()
    assert key.default() == "127.0.0.1"
    assert [option["label"] for option in field.config["options"]] == [
        "Living room (127.0.0.1)",
        "127.0.0.2",
    ]
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"] == DATA
    await hass.async_block_till_done()


async def test_ui_found_but_other_address_typed(hass, widg) -> None:
    flow = await start(hass, {"127.0.0.2": ""})
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert flow["data"] == DATA
    await hass.async_block_till_done()


async def test_ui_setup(hass, widg) -> None:
    flow = await start(hass, {})
    assert flow["step_id"] == "manual"

    widg.silent = True
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert flow["errors"] == {"base": "cannot_connect"}

    widg.silent, widg.dsp_version = False, 101
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert flow["errors"] == {"base": "unsupported_model"}

    widg.dsp_version = 100
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": " 127.0.0.1 "}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"] == DATA
    await hass.async_block_till_done()


async def test_search_does_not_block_setup(hass, widg) -> None:
    """A WI-DG may stop answering after a connection that asked nothing."""
    widg.stuck_after_empty_connection = True
    adapters = [
        {"enabled": True, "ipv4": [{"address": "127.0.0.1", "network_prefix": 32}]}
    ]
    with (
        patch.object(discovery.network, "async_get_adapters", return_value=adapters),
        patch.object(discovery, "DISCOVERY_PORT", 0),
        patch.object(discovery, "EXTRA_TIME", 0.1),
    ):
        flow = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    assert flow["step_id"] == "pick"
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "unavailable" not in states(hass).values()


async def test_ui_already_configured(hass, entry) -> None:
    flow = await start(hass, {"127.0.0.1": ""})  # already added, so not offered
    assert flow["step_id"] == "manual"
    assert flow["description_placeholders"] == {
        "checked": "254",
        "own": "192.168.1.10",
        "configured": "127.0.0.1",
    }
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    assert flow["reason"] == "already_configured"


async def test_ui_change_address(hass, entry) -> None:
    hass.config_entries.async_update_entry(entry, data={"host": "127.0.0.9"})
    flow = await entry.start_reconfigure_flow(hass)
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], DATA)
    await hass.async_block_till_done()
    assert flow["reason"] == "reconfigure_successful"
    assert entry.data == DATA
