# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep the computer awake by holding a systemd inhibitor lock.

The lock lives as long as the child process, so a crash of Traykit can never
leave the machine unable to sleep.
"""

from __future__ import annotations

import subprocess
import time

from traykit.services import runner

MODES = {
    "idle": "idle",                   # screen stays on, no auto-lock
    "system": "idle:sleep",           # also prevents suspend
    "lid": "idle:sleep:handle-lid-switch",  # keeps running with the lid closed
}


class KeepAwake:
    def __init__(self, popen=subprocess.Popen, clock=time.monotonic):
        self._popen, self._clock = popen, clock
        self._child = None
        self._until: float | None = None
        self.mode = "idle"

    @property
    def active(self) -> bool:
        if self._child is None:
            return False
        if self._child.poll() is not None:
            self._child = None
            return False
        if self._until is not None and self._clock() >= self._until:
            self.stop()
            return False
        return True

    def remaining(self) -> float | None:
        if not self.active or self._until is None:
            return None
        return max(0.0, self._until - self._clock())

    def start(self, mode: str = "idle", minutes: float | None = None) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        if not runner.available("systemd-inhibit"):
            raise runner.CommandError("systemd-inhibit is not installed")
        self.stop()
        self.mode = mode
        self._child = self._popen(
            ["systemd-inhibit", f"--what={MODES[mode]}", "--who=Traykit",
             "--why=Keep awake is on", "--mode=block", "sleep", "infinity"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self._until = None if not minutes else self._clock() + minutes * 60

    def stop(self) -> None:
        child, self._child, self._until = self._child, None, None
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()

    def toggle(self, mode: str = "idle") -> bool:
        if self.active:
            self.stop()
        else:
            self.start(mode)
        return self.active
