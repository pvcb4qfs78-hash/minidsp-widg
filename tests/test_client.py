"""Protocol tests."""

import asyncio

import pytest

from custom_components.minidsp_widg import client as client_module
from custom_components.minidsp_widg.client import (
    NotAppliedError,
    Status,
    UnsupportedModelError,
    WidgClient,
    WidgConnectionError,
    frame,
)

HOST = "127.0.0.1"


def test_frame() -> None:
    """Example from minidsp-rs."""
    assert frame(bytes.fromhex("05ffda02")) == bytes.fromhex("0505ffda02e5")


@pytest.mark.parametrize("padded", [True, False])
@pytest.mark.parametrize("split", [True, False])
@pytest.mark.parametrize("event", ["", "05ffda50"])
async def test_read(widg, padded, split, event) -> None:
    widg.padded, widg.split, widg.event = padded, split, bytes.fromhex(event)
    client = WidgClient(HOST)
    assert await client.identify() == "1.85"
    for _ in range(2):  # the second time, the padding is already known
        assert await client.get_status() == Status(1, 1, -37.0, True)
    assert {command[0] for command in widg.commands} == {0x31, 0x05}


@pytest.mark.parametrize("padded", [True, False])
@pytest.mark.parametrize("ack", [True, False])
@pytest.mark.parametrize(
    ("method", "value", "command", "field"),
    [
        ("set_volume", -20.5, "4229", "volume"),
        ("set_volume", 0.0, "4200", "volume"),
        ("set_volume", -127.0, "42fe", "volume"),
        ("set_mute", False, "1700", "mute"),
        ("set_source", 2, "3402", "source"),
        ("set_preset", 3, "250301", "preset"),
    ],
)
async def test_change(widg, padded, ack, method, value, command, field) -> None:
    widg.padded, widg.ack = padded, ack
    status = await getattr(WidgClient(HOST), method)(value)
    assert widg.commands[0] == bytes.fromhex(command)
    assert getattr(status, field) == value


@pytest.mark.parametrize(
    ("method", "value"),
    [("set_volume", 0.5), ("set_volume", -128), ("set_source", 3), ("set_preset", 4)],
)
async def test_out_of_range_is_never_sent(widg, method, value) -> None:
    with pytest.raises(ValueError):
        await getattr(WidgClient(HOST), method)(value)
    assert widg.commands == []


@pytest.mark.parametrize(
    ("start", "step", "result"),
    [(-37, 1, -36), (-37, -1, -38), (-0.5, 1, 0), (0, 1, 0), (-126.5, -1, -127)],
)
async def test_step_volume(widg, start, step, result) -> None:
    widg.settings[2] = int(start * -2)
    assert (await WidgClient(HOST).step_volume(step)).volume == result


async def test_quick_presses_all_count(widg) -> None:
    client = WidgClient(HOST)
    await asyncio.gather(*(client.step_volume(1) for _ in range(5)))
    assert (await client.get_status()).volume == -32
    await asyncio.gather(*(client.toggle_mute() for _ in range(3)))
    assert (await client.get_status()).mute is False


async def test_change_not_applied(widg) -> None:
    widg.ignore_changes = True
    with pytest.raises(NotAppliedError):
        await WidgClient(HOST).set_volume(-10)


async def test_quiet_while_loading_preset(widg, monkeypatch) -> None:
    monkeypatch.setattr(client_module, "TIMEOUT", 0.1)
    widg.missed_status_reads = 2
    assert (await WidgClient(HOST).set_preset(0)).preset == 0
    assert sum(command[0] == 0x25 for command in widg.commands) == 1


async def test_retry_after_dropped_connection(widg) -> None:
    widg.drop_connections = 1
    assert (await WidgClient(HOST).get_status()).volume == -37.0


async def test_failures(widg) -> None:
    widg.silent = True
    with pytest.raises(WidgConnectionError):
        await WidgClient(HOST).get_status()
    widg.silent, widg.dsp_version = False, 101
    with pytest.raises(UnsupportedModelError):
        await WidgClient(HOST).identify()


async def test_calls_do_not_overlap_and_connections_close(widg) -> None:
    client = WidgClient(HOST)
    await asyncio.gather(
        client.set_volume(-30), client.get_status(), client.set_volume(-31)
    )
    assert (await client.get_status()).volume == -31
    await asyncio.sleep(0.05)
    assert widg.open_connections == 0
