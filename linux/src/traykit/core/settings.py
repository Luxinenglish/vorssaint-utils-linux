# SPDX-License-Identifier: GPL-3.0-or-later
"""User settings: one JSON file, defaults merged in on read."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from traykit.core import features, paths, storage

SCHEMA = 1

DEFAULTS: dict[str, Any] = {
    "schema": SCHEMA,
    "installed": list(features.PRESETS["essentials"]),
    "onboarded": False,
    "clipboard": {"limit": 50, "ignore_secrets": True, "clean_urls": False},
    "monitor": {"interval_seconds": 2},
    "keepawake": {"mode": "idle"},
    "urlcleaner": {"global": "", "sites": "", "disabled": ""},
    "mixer": {"boost_limit": 150},
    "discord": {"client_id": "", "redirect_uri": "", "users": [], "guilds": [], "show_others": False,
                "sound": True},
    "modes": {"list": [], "active": ""},
    "presence": {"players": ["deezer"]},
}


def _merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or paths.config_dir() / "settings.json"
        self.reload()

    def reload(self) -> None:
        """Read the file again (another process, such as the CLI, changed it)."""
        stored = storage.read_json(self.path, {})
        self.data = _merge(DEFAULTS, stored if isinstance(stored, dict) else {})
        self.data["installed"] = features.normalize(self.data.get("installed", []))

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        node = self.data
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
        self.save()

    def save(self) -> None:
        storage.write_json(self.path, self.data)

    # Features hub -------------------------------------------------------
    def is_installed(self, key: str) -> bool:
        return key in self.data["installed"]

    def install(self, key: str, on: bool = True) -> None:
        current = set(self.data["installed"])
        current.add(key) if on else current.discard(key)
        self.data["installed"] = features.normalize(current)
        self.save()

    def apply_preset(self, name: str) -> None:
        self.data["installed"] = features.normalize(features.PRESETS[name])
        self.save()

    # Backup -------------------------------------------------------------
    def export_to(self, target: Path) -> None:
        storage.write_json(target, self.data)

    def import_from(self, source: Path) -> None:
        with open(source, encoding="utf-8") as fh:
            loaded = json.load(fh)
        if not isinstance(loaded, dict):
            raise ValueError("settings file must contain a JSON object")
        self.data = _merge(DEFAULTS, loaded)
        self.data["installed"] = features.normalize(self.data.get("installed", []))
        self.save()
