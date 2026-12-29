#!/usr/bin/env python3
"""Read-only connection test for a miniDSP behind a WI-DG.

    python3 test_widg.py 192.168.1.50

Needs Python 3.8 or newer and nothing else. It sends only two kinds of command,
"read hardware id" (0x31) and "read memory" (0x05), so it cannot change any
setting on the miniDSP. If it cannot connect, it looks for the WI-DG by trying
to open port 5333 on the 254 addresses around the one you gave, and checks
whether the address you gave has a web page (port 80).

SPDX-License-Identifier: Apache-2.0
Protocol details (framing, commands, addresses, source tables) are ported to
Python from minidsp-rs, https://github.com/mrene/minidsp-rs, revision
8e987f9d16c580482eda1b52692b3238c18d7ab8, licensed under the Apache License 2.0.
This is a modified, partial port, not the original work. See LICENSE.
"""

import argparse
import concurrent.futures
import ipaddress
import socket
import sys
import time

PORT = 5333
TIMEOUT = 5.0  # seconds to connect, and to wait for each answer
PADDED_SIZE = 64  # the WI-DG pads every answer to a 64-byte block
QUIET_TIME = 0.5  # a short answer followed by this much silence is not padded

ADDR_DSP_VERSION = 0xFFA1
ADDR_STATUS = 0xFFD8  # preset, source, volume, mute, then five other bytes
STATUS_SIZE = 9

MODELS = {
    (1, 51): "10x10 HD",
    (2, 22): "2x4",
    (2, 54): "nanoDIGI 2x8",
    (6, 95): "DDRC-88BM",
    (10, 100): "2x4 HD",
    (10, 101): "DDRC-24",
    (11, 97): "C-DSP 8x12 v2",
    (27, 100): "Flex",
    (32, 115): "Flex HTx",
}
MODELS_BY_HARDWARE = {1: "4x10 HD", 4: "miniSHARC 4x8", 14: "SHD"}


class TestFailed(Exception):
    """A problem to explain to the user."""


def source_names(hw_id, dsp_version):
    if hw_id in (2, 11):
        return ["TOSLINK", "S/PDIF"]
    if hw_id in (1, 4, 5):
        return ["S/PDIF", "TOSLINK", "AES/EBU"]
    if hw_id == 10:
        first = "Analog" if dsp_version in (100, 101) else "I2S"
        return [first, "TOSLINK", "USB"]
    if hw_id == 14:
        return ["TOSLINK", "S/PDIF", "AES/EBU", "RCA", "XLR", "USB", "LAN"]
    if hw_id in (17, 18):
        return ["TOSLINK", "S/PDIF", "AES/EBU", "USB", "LAN"]
    if hw_id == 27:
        return ["Analog", "TOSLINK", "S/PDIF", "USB", "Bluetooth"]
    if hw_id == 32:
        return ["Analog", "TOSLINK", "S/PDIF", "USB", "HDMI"]
    return []


def frame(command):
    """Length (counting itself), command, then a checksum of everything before."""
    body = bytes([len(command) + 1]) + command
    return body + bytes([sum(body) & 0xFF])


class Connection:
    def __init__(self, sock):
        self.sock = sock
        self.buffer = b""
        self.padded = None  # unknown until the first answer arrives

    def _receive(self, timeout):
        """Add incoming bytes to the buffer. False means nothing came in time."""
        self.sock.settimeout(max(timeout, 0.001))
        try:
            data = self.sock.recv(4096)
        except socket.timeout:
            return False
        if not data:
            raise TestFailed("The WI-DG closed the connection.")
        self.buffer += data
        return True

    def _next_answer(self, deadline):
        """Return one answer without its length byte. Answers have no checksum."""
        while True:
            if self.padded is None and self.buffer:
                # Collect a whole block before deciding, as Wi-Fi may split it.
                quiet = time.monotonic() + QUIET_TIME
                while len(self.buffer) < PADDED_SIZE:
                    if not self._receive(quiet - time.monotonic()):
                        break
                self.padded = len(self.buffer) >= PADDED_SIZE
            if self.padded is False:
                self.buffer = self.buffer.lstrip(b"\0")
            if self.buffer:
                length = self.buffer[0]
                size = PADDED_SIZE if self.padded else length
                if not 1 <= length <= PADDED_SIZE:
                    raise TestFailed(f"Unexpected data: {self.buffer[:64].hex()}")
                if len(self.buffer) >= size:
                    # Padding can be leftover memory, not zeros: always drop it.
                    answer = self.buffer[1:length]
                    self.buffer = self.buffer[size:]
                    return answer
            if time.monotonic() >= deadline:
                raise TestFailed(
                    "Connected, but no usable answer arrived in time.\n"
                    f"  Leftover data: {self.buffer[:64].hex() or 'none'}"
                )
            self._receive(deadline - time.monotonic())

    def ask(self, command, prefix, size):
        """Send a command; return `size` bytes from the answer matching `prefix`.

        Some firmware adds zeros to the end of an answer, so longer is fine.

        The miniDSP also announces changes by itself (someone turning the volume
        knob, say), so anything that is not our answer is skipped.
        """
        packet = frame(command)
        print(f"  sent     {packet.hex()}")
        self.sock.settimeout(TIMEOUT)
        self.sock.sendall(packet)
        deadline = time.monotonic() + TIMEOUT
        while True:
            answer = self._next_answer(deadline)
            matches = answer.startswith(prefix) and len(answer) >= len(prefix) + size
            print(f"  {'received' if matches else 'skipped '} {answer.hex()}")
            if matches:
                return answer[len(prefix) : len(prefix) + size]

    def read_memory(self, address, size):
        prefix = b"\x05" + address.to_bytes(2, "big")
        return self.ask(prefix + bytes([size]), prefix, size)


def check_port(host, port=PORT):
    """Return "open", "refused" (a device is there) or "silent"."""
    try:
        with socket.create_connection((host, port), timeout=2) as sock:
            if port == PORT:
                # Ask something: connections closed without a question are suspected
                # of leaving the WI-DG or the miniDSP unable to answer.
                sock.sendall(frame(b"\x31"))
                try:
                    sock.recv(4096)
                except OSError:
                    pass
    except ConnectionRefusedError:
        return "refused"
    except OSError:
        return "silent"
    return "open"


def search(host):
    """Look for the WI-DG on the addresses that share the first three numbers."""
    try:
        network = ipaddress.IPv4Network(f"{host}/24", strict=False)
    except ValueError:
        return "Give the address as four numbers, for example 192.168.1.50."
    if not network.is_private:
        return f"{host} is not a home network address. Check it for typing mistakes."
    print(f"\nNo connection. Searching {network} for the WI-DG (up to a minute) ...")
    web = check_port(host, 80)
    print(f"  Web page port on {host}: {web}")
    hosts = [str(address) for address in network.hosts()]
    with concurrent.futures.ThreadPoolExecutor(32) as pool:
        results = dict(zip(hosts, pool.map(check_port, hosts)))
    found = [h for h in hosts if results[h] == "open"]
    others = [h for h in hosts if results[h] == "refused"]
    print(f"  Possible WI-DG at:           {', '.join(found) or 'none'}")
    print(f"  Other devices that answered: {len(others)}")
    if host in found:
        return "The WI-DG answered this time. Run the same command again."
    if found:
        return f"Wrong address? Run the test again with {found[0]}"
    if web == "open":
        return (
            f"{host} has a web page, but its miniDSP control port ({PORT}) does "
            "not answer. Check that this is the WI-DG and not the router, and "
            "that the miniDSP is on and connected to it by USB."
        )
    if others or web == "refused":
        return (
            "This device can reach the network, but found no WI-DG on it. "
            "The WI-DG may be off, on another network, or at another address."
        )
    return (
        "Nothing answered at all. This device may be on another network, or "
        "blocked from reaching local devices."
    )


def run(host):
    print(f"Connecting to {host}, port {PORT} ...")
    try:
        sock = socket.create_connection((host, PORT), timeout=TIMEOUT)
    except ConnectionRefusedError:
        raise  # a device is at this address, so main() explains it
    except OSError as err:
        print(f"  {err}")
        raise TestFailed(search(host)) from err
    with sock:
        print("Connected. Raw messages:")
        device = Connection(sock)
        fw_major, fw_minor, hw_id = device.ask(b"\x31", b"\x31", 3)
        dsp_version = device.read_memory(ADDR_DSP_VERSION, 1)[0]
        status = device.read_memory(ADDR_STATUS, STATUS_SIZE)

    preset, source, volume, mute = status[:4]
    model = MODELS.get((hw_id, dsp_version)) or MODELS_BY_HARDWARE.get(hw_id)
    names = source_names(hw_id, dsp_version)
    source_name = names[source] if source < len(names) else "unknown name"
    mute_name = {0: "off", 1: "on"}.get(mute, "unexpected value")

    print()
    print(
        f"Model:   {model or 'not recognised'} "
        f"(hardware {hw_id}, DSP {dsp_version}, firmware {fw_major}.{fw_minor})"
    )
    print(f"Volume:  {-volume / 2:.1f} dB")
    print(f"Mute:    {mute_name} (raw {mute})")
    print(f"Source:  {source_name} (raw {source})")
    print(f"Preset:  {preset + 1} (raw {preset})")
    print()
    print("All four values were read. Check that they match the real miniDSP.")


def main():
    parser = argparse.ArgumentParser(description="Read-only WI-DG connection test")
    parser.add_argument("host", help="IP address of the WI-DG, e.g. 192.168.1.50")
    host = parser.parse_args().host
    try:
        run(host)
    except TestFailed as err:
        problem = str(err)
    except socket.timeout:
        problem = "Connected, but sending to the WI-DG timed out."
    except ConnectionRefusedError:
        problem = (
            f"Something is at {host}, but it refused port {PORT}. Is it the WI-DG?"
        )
    except OSError as err:
        problem = f"Network error: {err}"
    else:
        return 0
    print(f"\nTEST FAILED: {problem}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
