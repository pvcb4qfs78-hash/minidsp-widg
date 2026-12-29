"""Tests for finding WI-DGs, with real messages on a local socket."""

import asyncio
import socket
from unittest.mock import patch

import pytest

from custom_components.minidsp_widg import client, discovery

# Example announcement from minidsp-rs.
ANNOUNCEMENT = bytes.fromhex(
    "801205a00000aabbccddeeff0000c0a8798dde030033ab64000000000000ac0000000008"
    "50524f4455435400fca151984369aa6c76acbaaf3783be61f569d0981ce095f26b81d860"
)


@pytest.fixture
def port(socket_enabled):
    """Use a free port and short waiting times."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        number = sock.getsockname()[1]
    with (
        patch.object(discovery, "DISCOVERY_PORT", number),
        patch.object(discovery, "SEARCH_TIME", 0.5),
        patch.object(discovery, "EXTRA_TIME", 0.1),
    ):
        yield number


def adapter(address: str, prefix: int, enabled: bool = True) -> dict:
    return {
        "enabled": enabled,
        "ipv4": [{"address": address, "network_prefix": prefix}],
    }


@pytest.fixture(autouse=True)
def adapters():
    """Pretend that Home Assistant has no network adapters."""
    with patch.object(discovery.network, "async_get_adapters", return_value=[]) as mock:
        yield mock


async def search(hass, port: int, *messages: bytes) -> dict[str, str]:
    task = asyncio.create_task(discovery.async_discover(hass))
    await asyncio.sleep(0.05)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for message in messages:
            sock.sendto(message, ("127.0.0.1", port))
    result = await task
    assert result.own == [
        ip["address"]
        for item in await discovery.network.async_get_adapters(hass)
        for ip in item["ipv4"]
    ]
    return result.found


async def test_found(hass, port) -> None:
    """The sender's address counts, and repeats are listed once."""
    result = await search(hass, port, b"junk", ANNOUNCEMENT, ANNOUNCEMENT)
    assert result == {"127.0.0.1": "PRODUCT"}


async def test_nothing_found(hass, port) -> None:
    assert await search(hass, port, b"", b"\x80" * 40, ANNOUNCEMENT[:40]) == {}


async def test_port_in_use(hass, port) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", port))
        assert (await discovery.async_discover(hass)).found == {}


async def test_found_without_announcement(hass, port, widg, adapters) -> None:
    adapters.return_value = [adapter("127.0.0.1", 32)]
    assert await search(hass, port) == {"127.0.0.1": ""}
    assert {command[0] for command in widg.commands} == {0x31, 0x05}  # only reads


async def test_name_from_announcement_is_kept(hass, port, widg, adapters) -> None:
    adapters.return_value = [adapter("127.0.0.1", 32)]
    assert await search(hass, port, ANNOUNCEMENT) == {"127.0.0.1": "PRODUCT"}


async def test_closed_port(hass, port, adapters) -> None:
    adapters.return_value = [adapter("127.0.0.1", 32)]
    with patch.object(client, "PORT", 1):
        assert await search(hass, port) == {}


async def test_listed_when_not_answering(hass, port, widg, adapters) -> None:
    adapters.return_value = [adapter("127.0.0.1", 32)]
    widg.silent = True
    assert await search(hass, port) == {"127.0.0.1": ""}


async def test_second_try(hass, port, adapters) -> None:
    adapters.return_value = [adapter("127.0.0.1", 32)]
    with patch.object(discovery, "_check", side_effect=[False, True]):
        assert await search(hass, port) == {"127.0.0.1": ""}


def test_addresses_to_check() -> None:
    hosts = discovery.addresses_to_check(
        [
            adapter("192.168.1.10", 24),
            adapter("10.1.2.3", 8),  # only the nearest 254
            adapter("8.8.8.8", 24),  # not a home network
            adapter("192.168.9.1", 24, enabled=False),
        ]
    )
    assert len(hosts) == 508
    assert "192.168.1.50" in hosts
    assert "10.1.2.254" in hosts
