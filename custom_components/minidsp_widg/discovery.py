"""Find WI-DGs from the messages they broadcast and by trying nearby addresses.

SPDX-License-Identifier: Apache-2.0
The port and message layout are ported to Python from minidsp-rs,
https://github.com/mrene/minidsp-rs, revision
8e987f9d16c580482eda1b52692b3238c18d7ab8, licensed under the Apache License 2.0.
This is a modified, partial port, not the original work. See LICENSE and NOTICE.
"""

import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass
from ipaddress import IPv4Network

from homeassistant.components import network
from homeassistant.components.network import Adapter
from homeassistant.core import HomeAssistant

from .client import WidgClient

_LOGGER = logging.getLogger(__name__)

DISCOVERY_PORT = 3999
SEARCH_TIME = 8.0  # to wait for the first WI-DG
EXTRA_TIME = 1.5  # to wait for others after that
NAME_LENGTH_AT = 35

# How many addresses to try at once, and the seconds to wait for each.
SCAN_PASSES = ((128, 1.5), (64, 3.0))


@dataclass(frozen=True)
class SearchResult:
    """What a search found and where it looked."""

    found: dict[str, str]  # names by IP address
    checked: int  # number of addresses tried
    own: list[str]  # Home Assistant's own addresses


def parse_name(data: bytes) -> str | None:
    """Return the name in an announcement, or None if it is something else."""
    if len(data) <= NAME_LENGTH_AT:
        return None
    start = NAME_LENGTH_AT + 1
    name = data[start : start + data[NAME_LENGTH_AT]]
    if len(name) < data[NAME_LENGTH_AT]:
        return None
    text = name.decode("utf-8", "replace").strip("\0 ")
    return text if text.isprintable() else ""


class _Listener(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.found: dict[str, str] = {}
        self.first = asyncio.Event()

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        _LOGGER.debug("Announcement from %s: %s", addr[0], data.hex())
        if (name := parse_name(data)) is not None:
            self.found[addr[0]] = name
            self.first.set()


async def _listen(listener: _Listener) -> None:
    """Collect announcements until some time after the first WI-DG is found."""
    try:
        transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: listener, local_addr=("0.0.0.0", DISCOVERY_PORT)
        )
    except OSError as err:  # another program is using the port
        _LOGGER.debug("Cannot listen for announcements: %s", err)
        return
    try:
        with suppress(TimeoutError):
            async with asyncio.timeout(SEARCH_TIME):
                await listener.first.wait()
                await asyncio.sleep(EXTRA_TIME)
    finally:
        transport.close()


def addresses_to_check(adapters: list[Adapter]) -> list[str]:
    """Return the addresses near Home Assistant's own, at most 254 per network."""
    hosts: dict[str, None] = {}
    for adapter in adapters:
        if not adapter["enabled"]:
            continue
        for ip in adapter["ipv4"]:
            prefix = max(ip["network_prefix"], 24)
            subnet = IPv4Network(f"{ip['address']}/{prefix}", strict=False)
            if subnet.is_private:
                hosts.update(dict.fromkeys(map(str, subnet.hosts())))
    return list(hosts)


async def _check(host: str, limit: asyncio.Semaphore, connect_time: float) -> bool:
    async with limit:
        return await WidgClient(host).is_widg(connect_time)


async def _scan(hosts: list[str], listener: _Listener) -> None:
    """Try the control port of every address: quickly, then more patiently."""
    for parallel, connect_time in SCAN_PASSES:
        limit = asyncio.Semaphore(parallel)

        async def check(host: str, limit=limit, connect_time=connect_time) -> None:
            if await _check(host, limit, connect_time):
                listener.found.setdefault(host, "")
                listener.first.set()

        await asyncio.gather(*map(check, hosts))
        if listener.found:
            return


async def async_discover(hass: HomeAssistant) -> SearchResult:
    """Find the WI-DGs on this network.

    Announcements do not reach every network, so nearby addresses are tried too.
    """
    adapters = await network.async_get_adapters(hass)
    hosts = addresses_to_check(adapters)
    listener = _Listener()
    await asyncio.gather(_listen(listener), _scan(hosts, listener))
    own = [ip["address"] for a in adapters if a["enabled"] for ip in a["ipv4"]]
    result = SearchResult(listener.found, len(hosts), own)
    _LOGGER.debug("Search result: %s", result)
    return result
