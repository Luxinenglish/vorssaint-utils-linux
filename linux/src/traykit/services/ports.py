# SPDX-License-Identifier: GPL-3.0-or-later
"""Listening sockets from `ss`, with the process that owns each one."""

from __future__ import annotations

import re
from dataclasses import dataclass

from traykit.services import runner

_USERS = re.compile(r'\("([^"]*)",pid=(\d+),fd=\d+\)')


@dataclass(frozen=True)
class Listener:
    protocol: str
    address: str
    port: int
    process: str | None
    pid: int | None

    @property
    def is_local_only(self) -> bool:
        return self.address in ("127.0.0.1", "::1", "[::1]") or self.address.startswith("127.")


def _split_endpoint(endpoint: str) -> tuple[str, int] | None:
    host, sep, port = endpoint.rpartition(":")
    if not sep or not port.isdigit():
        return None
    host = host.strip("[]")
    if "%" in host:  # interface scope, e.g. 127.0.0.53%lo
        host = host.split("%", 1)[0]
    return host or "*", int(port)


def parse_ss(text: str) -> list[Listener]:
    result = []
    seen = set()
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0] in ("LISTEN", "UNCONN"):
            # With a single socket type, ss leaves out the Netid column.
            parts.insert(0, "tcp" if parts[0] == "LISTEN" else "udp")
        if len(parts) < 5:
            continue
        protocol, state = parts[0], parts[1]
        if protocol == "udp" and state != "UNCONN":
            continue
        if protocol == "tcp" and state != "LISTEN":
            continue
        endpoint = _split_endpoint(parts[4])
        if endpoint is None:
            continue
        match = _USERS.search(line)
        name, pid = (match.group(1), int(match.group(2))) if match else (None, None)
        key = (protocol, endpoint[0], endpoint[1], pid)
        if key in seen:
            continue
        seen.add(key)
        result.append(Listener(protocol, endpoint[0], endpoint[1], name, pid))
    return sorted(result, key=lambda listener: (listener.port, listener.protocol, listener.address))


def listeners(run=runner.run, include_udp: bool = False) -> list[Listener]:
    flags = "-ltnupH" if include_udp else "-ltnpH"
    return parse_ss(run(["ss", flags]))
