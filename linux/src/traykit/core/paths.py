# SPDX-License-Identifier: GPL-3.0-or-later
"""XDG locations, overridable through TRAYKIT_HOME for tests and portable use."""

from __future__ import annotations

import os
from pathlib import Path


def _base(env: str, default: str) -> Path:
    root = os.environ.get("TRAYKIT_HOME")
    if root:
        return Path(root) / env.lower()
    return Path(os.environ.get(env) or Path.home() / default)


def config_dir() -> Path:
    return _base("XDG_CONFIG_HOME", ".config") / "traykit"


def data_dir() -> Path:
    return _base("XDG_DATA_HOME", ".local/share") / "traykit"


def cache_dir() -> Path:
    return _base("XDG_CACHE_HOME", ".cache") / "traykit"


def ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path
