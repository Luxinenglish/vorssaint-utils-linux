# SPDX-License-Identifier: GPL-3.0-or-later
"""Run short helper commands with a timeout; never through a shell."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence


class CommandError(RuntimeError):
    pass


def run(args: Sequence[str], timeout: float = 5.0, check: bool = True) -> str:
    if shutil.which(args[0]) is None:
        raise CommandError(f"{args[0]} is not installed")
    try:
        proc = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout,
                              errors="replace", env=None)
    except subprocess.TimeoutExpired as exc:
        raise CommandError(f"{args[0]} timed out") from exc
    if check and proc.returncode != 0:
        raise CommandError(proc.stderr.strip() or f"{args[0]} exited with {proc.returncode}")
    return proc.stdout


def available(name: str) -> bool:
    return shutil.which(name) is not None
