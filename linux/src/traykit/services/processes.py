# SPDX-License-Identifier: GPL-3.0-or-later
"""Processes from /proc: list them by memory or CPU and end them."""

from __future__ import annotations

import os
import signal
import time
from dataclasses import dataclass
from pathlib import Path

PROC = Path("/proc")
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
TICKS = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


@dataclass(frozen=True)
class Process:
    pid: int
    name: str
    command: str
    uid: int
    rss: int
    cpu_ticks: int
    cpu_percent: float = 0.0


def _stat_fields(text: str) -> tuple[str, list[str]]:
    # The name sits in parentheses and may itself contain spaces or parentheses.
    open_, close = text.find("("), text.rfind(")")
    return text[open_ + 1:close], text[close + 2:].split()


def read_process(pid: int, proc: Path = PROC) -> Process | None:
    base = proc / str(pid)
    try:
        name, fields = _stat_fields((base / "stat").read_text())
        statm = (base / "statm").read_text().split()
        raw_cmd = (base / "cmdline").read_bytes()
        uid = base.stat().st_uid
    except (OSError, ValueError, IndexError):
        return None
    command = raw_cmd.replace(b"\0", b" ").decode(errors="replace").strip() or f"[{name}]"
    utime, stime = int(fields[11]), int(fields[12])
    return Process(pid, name, command, uid, int(statm[1]) * PAGE, utime + stime)


def list_processes(proc: Path = PROC, only_uid: int | None = None) -> list[Process]:
    result = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        p = read_process(int(entry.name), proc)
        if p and (only_uid is None or p.uid == only_uid):
            result.append(p)
    return result


class ProcessSampler:
    """CPU percentages need two samples; this keeps the previous one."""

    def __init__(self, proc: Path = PROC, clock=time.monotonic):
        self.proc, self.clock = proc, clock
        self._ticks: dict[int, int] = {}
        self._at = clock()

    def sample(self, only_uid: int | None = None) -> list[Process]:
        now = self.clock()
        elapsed = max(now - self._at, 1e-6)
        procs = list_processes(self.proc, only_uid)
        result = []
        for p in procs:
            prev = self._ticks.get(p.pid, p.cpu_ticks)
            pct = 100.0 * (p.cpu_ticks - prev) / TICKS / elapsed
            result.append(Process(p.pid, p.name, p.command, p.uid, p.rss, p.cpu_ticks, max(0.0, pct)))
        self._ticks = {p.pid: p.cpu_ticks for p in procs}
        self._at = now
        return result


def top(processes: list[Process], by: str = "memory", limit: int = 15) -> list[Process]:
    key = (lambda p: p.rss) if by == "memory" else (lambda p: p.cpu_percent)
    return sorted(processes, key=key, reverse=True)[:limit]


def terminate(pid: int, force: bool = False, kill=os.kill) -> None:
    """Send SIGTERM (or SIGKILL). Refuses PID 1 and our own process."""
    if pid <= 1 or pid == os.getpid():
        raise PermissionError(f"refusing to signal process {pid}")
    kill(pid, signal.SIGKILL if force else signal.SIGTERM)
