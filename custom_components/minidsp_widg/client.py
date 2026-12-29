"""Talk to a miniDSP 2x4 HD through a WI-DG.

SPDX-License-Identifier: Apache-2.0
Protocol details (framing, commands, addresses, source numbers) are ported to
Python from minidsp-rs, https://github.com/mrene/minidsp-rs, revision
8e987f9d16c580482eda1b52692b3238c18d7ab8, licensed under the Apache License 2.0.
This is a modified, partial port, not the original work. See LICENSE and NOTICE.
"""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass

PORT = 5333
TIMEOUT = 5.0  # to connect, and to wait for each answer
APPLY_TIMEOUT = 10.0  # for a change to show up in the status
ACK_TIMEOUT = 2.0
APPLY_POLL = 0.3
RETRY_DELAY = 1.0

PADDED_SIZE = 64  # the WI-DG can pad every answer to a 64-byte block
QUIET_TIME = 0.5  # a short answer followed by this much silence is not padded

CMD_READ_MEMORY = 0x05
CMD_SET_MUTE = 0x17
CMD_SET_PRESET = 0x25
CMD_READ_HARDWARE = 0x31
CMD_SET_SOURCE = 0x34
CMD_SET_VOLUME = 0x42
PRESET_CHANGED = 0xAB

ADDR_DSP_VERSION = 0xFFA1
ADDR_STATUS = 0xFFD8  # preset, source, volume, mute, then five other bytes
STATUS_SIZE = 9

MODEL_2X4HD = (10, 100)  # hardware id, DSP version
SOURCES = ("analog", "toslink", "usb")  # position is the device's number
PRESET_COUNT = 4
MIN_VOLUME = -127.0
MAX_VOLUME = 0.0


class WidgError(Exception):
    """Something went wrong while talking to the miniDSP."""


class WidgConnectionError(WidgError):
    """The WI-DG could not be reached or did not answer properly."""


class UnreachableError(WidgConnectionError):
    """No connection could be made at all."""


class UnsupportedModelError(WidgError):
    """The miniDSP is not a 2x4 HD."""


class NotAppliedError(WidgError):
    """The miniDSP did not take over a requested change."""


@dataclass(frozen=True)
class Status:
    """Current settings. Preset and source are numbered from 0."""

    preset: int
    source: int
    volume: float
    mute: bool


def frame(command: bytes) -> bytes:
    """Add the length (counting itself) and a checksum of everything before."""
    body = bytes([len(command) + 1]) + command
    return body + bytes([sum(body) & 0xFF])


class _Session:
    """One open connection."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        padded: bool | None,
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._buffer = b""
        self.padded = padded  # None until the first answer shows which it is

    async def _receive(self) -> None:
        data = await self._reader.read(4096)
        if not data:
            raise WidgConnectionError("The WI-DG closed the connection")
        self._buffer += data

    async def _detect_padding(self) -> None:
        """Collect a whole block before deciding, as Wi-Fi may split it."""
        with suppress(TimeoutError):
            async with asyncio.timeout(QUIET_TIME):
                while len(self._buffer) < PADDED_SIZE:
                    await self._receive()
        self.padded = len(self._buffer) >= PADDED_SIZE

    async def _next_answer(self) -> bytes:
        """Return one answer without its length byte. Answers have no checksum."""
        while True:
            if self.padded is None and self._buffer:
                await self._detect_padding()
            if self.padded is False:
                self._buffer = self._buffer.lstrip(b"\0")
            if self._buffer:
                length = self._buffer[0]
                if not 1 <= length <= PADDED_SIZE:
                    raise WidgConnectionError("The WI-DG sent unexpected data")
                size = PADDED_SIZE if self.padded else length
                if len(self._buffer) >= size:
                    # Padding can be leftover memory, not zeros: always drop it.
                    answer = self._buffer[1:length]
                    self._buffer = self._buffer[size:]
                    return answer
            await self._receive()

    async def _send(
        self, command: bytes, matches: Callable[[bytes], bool], timeout: float
    ) -> bytes:
        """Send a command and return the first answer that matches.

        The miniDSP also announces changes by itself, so other messages are
        skipped.
        """
        async with asyncio.timeout(timeout):
            self._writer.write(frame(command))
            await self._writer.drain()
            while not matches(answer := await self._next_answer()):
                pass
            return answer

    async def _ask(self, command: bytes, prefix: bytes, size: int) -> bytes:
        """Return `size` bytes from the answer. Some firmware adds extra zeros."""
        end = len(prefix) + size
        answer = await self._send(
            command,
            lambda data: data.startswith(prefix) and len(data) >= end,
            TIMEOUT,
        )
        return answer[len(prefix) : end]

    async def _read_memory(self, address: int, size: int) -> bytes:
        prefix = bytes([CMD_READ_MEMORY]) + address.to_bytes(2, "big")
        return await self._ask(prefix + bytes([size]), prefix, size)

    async def identify(self) -> str:
        """Check that this is a 2x4 HD and return its firmware version."""
        command = bytes([CMD_READ_HARDWARE])
        major, minor, hardware = await self._ask(command, command, 3)
        dsp_version = (await self._read_memory(ADDR_DSP_VERSION, 1))[0]
        if (hardware, dsp_version) != MODEL_2X4HD:
            raise UnsupportedModelError(
                f"Unsupported miniDSP: hardware {hardware}, DSP {dsp_version}"
            )
        return f"{major}.{minor}"

    async def status(self) -> Status:
        preset, source, volume, mute = (
            await self._read_memory(ADDR_STATUS, STATUS_SIZE)
        )[:4]
        return Status(preset, source, volume / -2 if volume else 0.0, mute == 1)

    async def change(
        self,
        command: bytes,
        acknowledged: Callable[[bytes], bool],
        applied: Callable[[Status], bool],
    ) -> Status:
        """Send a change, then read the status until it shows the change."""
        # The status decides whether it worked, so a missing acknowledgement
        # is not an error by itself.
        with suppress(TimeoutError):
            await self._send(command, acknowledged, ACK_TIMEOUT)
        try:
            async with asyncio.timeout(APPLY_TIMEOUT):
                while True:
                    # It may miss a question while it is loading a preset.
                    with suppress(TimeoutError):
                        if applied(status := await self.status()):
                            return status
                    await asyncio.sleep(APPLY_POLL)
        except TimeoutError as err:
            raise NotAppliedError("The miniDSP did not confirm the change") from err


def _is_ack(answer: bytes) -> bool:
    return not answer.strip(b"\0")


class WidgClient:
    """Control a miniDSP 2x4 HD.

    Every call opens a connection and closes it again, which leaves the WI-DG
    free for the miniDSP app in between.
    """

    def __init__(self, host: str) -> None:
        self._host = host
        self._lock = asyncio.Lock()  # one connection at a time
        self._step_lock = asyncio.Lock()  # so quick button presses all count
        self._padded: bool | None = None

    async def identify(self) -> str:
        """Check that this is a 2x4 HD and return its firmware version."""
        return await self._run(_Session.identify)

    async def is_widg(self, connect_time: float) -> bool:
        """Return whether something accepts connections on the control port.

        Always ask something: connections that were closed without a question are
        suspected of leaving the WI-DG or the miniDSP unable to answer.
        """
        async with self._lock:
            try:
                await self._run_once(_Session.identify, connect_time)
            except UnreachableError:
                return False
            except WidgError:
                pass  # list it anyway, so that setup can explain the problem
            return True

    async def get_status(self) -> Status:
        """Read volume, mute, source and preset."""
        return await self._run(_Session.status)

    async def set_volume(self, volume: float) -> Status:
        """Set the master volume in dB, in steps of 0.5."""
        if not MIN_VOLUME <= volume <= MAX_VOLUME:
            raise ValueError(f"Volume out of range: {volume}")
        raw = round(-volume * 2)
        return await self._change(
            bytes([CMD_SET_VOLUME, raw]), _is_ack, lambda s: s.volume == raw / -2
        )

    async def step_volume(self, step: float) -> Status:
        """Raise or lower the volume by some dB, stopping at the limits."""
        async with self._step_lock:
            volume = (await self.get_status()).volume + step
            return await self.set_volume(min(MAX_VOLUME, max(MIN_VOLUME, volume)))

    async def set_mute(self, mute: bool) -> Status:
        """Mute or unmute all outputs."""
        return await self._change(
            bytes([CMD_SET_MUTE, mute]), _is_ack, lambda s: s.mute == mute
        )

    async def toggle_mute(self) -> Status:
        """Unmute if muted, otherwise mute."""
        async with self._step_lock:
            return await self.set_mute(not (await self.get_status()).mute)

    async def set_source(self, source: int) -> Status:
        """Select an input by its position in SOURCES."""
        if not 0 <= source < len(SOURCES):
            raise ValueError(f"Unknown source: {source}")
        return await self._change(
            bytes([CMD_SET_SOURCE, source]), _is_ack, lambda s: s.source == source
        )

    async def set_preset(self, preset: int) -> Status:
        """Activate a preset, counting from 0."""
        if not 0 <= preset < PRESET_COUNT:
            raise ValueError(f"Unknown preset: {preset}")
        return await self._change(
            bytes([CMD_SET_PRESET, preset, 1]),  # 1: load it right away
            lambda data: data[:1] == bytes([PRESET_CHANGED]),
            lambda s: s.preset == preset,
        )

    async def _change(
        self,
        command: bytes,
        acknowledged: Callable[[bytes], bool],
        applied: Callable[[Status], bool],
    ) -> Status:
        return await self._run(lambda s: s.change(command, acknowledged, applied))

    async def _run[T](self, action: Callable[[_Session], Awaitable[T]]) -> T:
        """Run one action at a time, trying once more if the connection fails.

        Repeating is safe because every command sets an absolute value.
        """
        async with self._lock:
            try:
                return await self._run_once(action)
            except WidgConnectionError:
                await asyncio.sleep(RETRY_DELAY)
                return await self._run_once(action)

    async def _run_once[T](
        self,
        action: Callable[[_Session], Awaitable[T]],
        connect_time: float | None = None,
    ) -> T:
        try:
            async with asyncio.timeout(connect_time or TIMEOUT):
                reader, writer = await asyncio.open_connection(self._host, PORT)
        except (OSError, TimeoutError) as err:
            self._padded = None
            raise UnreachableError(f"Cannot reach the WI-DG: {err}") from err
        try:
            session = _Session(reader, writer, self._padded)
            result = await action(session)
            self._padded = session.padded
            return result
        except WidgError:
            self._padded = None
            raise
        except TimeoutError as err:
            self._padded = None
            raise WidgConnectionError("The WI-DG did not answer in time") from err
        except OSError as err:
            self._padded = None
            raise WidgConnectionError(f"Lost the WI-DG: {err}") from err
        finally:
            writer.close()
            with suppress(OSError, TimeoutError):
                async with asyncio.timeout(1):
                    await writer.wait_closed()
