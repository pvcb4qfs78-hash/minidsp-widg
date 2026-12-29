"""A pretend WI-DG on a real local socket."""

import asyncio
from unittest.mock import patch

import pytest

from custom_components.minidsp_widg import client

# Padding taken from a real WI-DG capture in minidsp-rs: leftover memory, not zeros.
JUNK = bytes.fromhex(
    "da01bb23f90100bb253dbb9419bb13b6bb2394f682f628986b040024bb440db4f6061c6c0400"
    "32bb43ed3cf606f632bb12aabb1407bb5409f62811"
)


class FakeWidg:
    """Answers like a 2x4 HD with firmware 1.85."""

    def __init__(self) -> None:
        self.settings = [1, 1, 0x4A, 1]  # preset, source, volume, mute
        self.dsp_version = 100
        self.padded = True
        self.split = False
        self.silent = False
        self.ack = True
        self.ignore_changes = False
        self.drop_connections = 0
        self.missed_status_reads = 0
        self.stuck_after_empty_connection = False
        self.event = b""  # an unrequested message sent before each answer
        self.commands: list[bytes] = []
        self.open_connections = 0

    def _answer(self, command: bytes) -> bytes | None:
        """Return the answer without its length."""
        code, args = command[0], command[1:]
        if code == 0x31:  # as sent by a real device
            return bytes.fromhex("3101550a00000000000000")
        if command == bytes.fromhex("05ffa101"):
            return bytes.fromhex("05ffa1") + bytes([self.dsp_version])
        if command == bytes.fromhex("05ffd809"):  # as sent by a real device
            return (
                bytes.fromhex("05ffd8")
                + bytes(self.settings)
                + bytes.fromhex("ffffffff00")
            )
        position = {0x25: 0, 0x34: 1, 0x42: 2, 0x17: 3}[code]
        if not self.ignore_changes:
            self.settings[position] = args[0]
        if not self.ack:
            return None
        return b"\xab" if code == 0x25 else b""

    def _pack(self, answer: bytes) -> bytes:
        data = bytes([len(answer) + 1]) + answer
        return (data + JUNK + bytes(64))[:64] if self.padded else data

    async def handle(self, reader, writer) -> None:
        self.open_connections += 1
        commands_before = len(self.commands)
        try:
            while size := await reader.read(1):
                rest = await reader.readexactly(size[0])
                assert rest[-1] == sum(size + rest[:-1]) & 0xFF
                self.commands.append(rest[:-1])
                if self.drop_connections:
                    self.drop_connections -= 1
                    return
                if self.silent:
                    continue
                if rest[0] == 0x05 and self.missed_status_reads:
                    self.missed_status_reads -= 1
                    continue
                answer = self._answer(rest[:-1])
                if answer is None:
                    continue
                data = self._pack(answer)
                if self.event:
                    data = self._pack(self.event) + data
                if self.split:
                    writer.write(data[:3])
                    await writer.drain()
                    await asyncio.sleep(0.02)
                    data = data[3:]
                writer.write(data)
                await writer.drain()
        except ConnectionError:
            pass
        finally:
            self.open_connections -= 1
            if self.stuck_after_empty_connection:
                self.silent |= len(self.commands) == commands_before
            writer.close()


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load the integration."""


@pytest.fixture
async def widg(socket_enabled):
    """Run a pretend WI-DG, with short waiting times."""
    fake = FakeWidg()
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    with (
        patch.object(client, "PORT", server.sockets[0].getsockname()[1]),
        patch.object(client, "TIMEOUT", 0.5),
        patch.object(client, "APPLY_TIMEOUT", 0.5),
        patch.object(client, "ACK_TIMEOUT", 0.2),
        patch.object(client, "QUIET_TIME", 0.1),
        patch.object(client, "APPLY_POLL", 0.02),
        patch.object(client, "RETRY_DELAY", 0.01),
    ):
        yield fake
    server.close()
