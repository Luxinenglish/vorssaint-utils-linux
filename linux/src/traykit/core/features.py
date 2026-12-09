# SPDX-License-Identifier: GPL-3.0-or-later
"""The catalog of features and the presets that install several at once."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    key: str
    title: str
    summary: str
    icon: str
    requires: tuple[str, ...] = ()  # executables the feature needs


CATALOG: tuple[Feature, ...] = (
    Feature("mixer", "Volume mixer", "Per-app volume, mute and output routing.",
            "audio-volume-high-symbolic", ("pactl",)),
    Feature("monitor", "System monitor", "CPU, memory, temperatures, disks, network and battery.",
            "utilities-system-monitor-symbolic"),
    Feature("clipboard", "Clipboard history", "Keep the last copies and paste them again.",
            "edit-paste-symbolic"),
    Feature("snippets", "Text snippets", "Saved text you copy back in one click.",
            "insert-text-symbolic"),
    Feature("keepawake", "Keep awake", "Stop the screen from locking and the computer from sleeping.",
            "weather-clear-night-symbolic", ("systemd-inhibit",)),
    Feature("ports", "Port manager", "See which process listens on which port, and stop it.",
            "network-server-symbolic", ("ss",)),
    Feature("processes", "Process killer", "Find the heaviest processes and end them.",
            "process-stop-symbolic"),
    Feature("cleaner", "Cleaner", "Find caches, thumbnails and trash you can reclaim.",
            "user-trash-symbolic"),
    Feature("urlcleaner", "URL cleaner", "Strip tracking parameters from copied links.",
            "edit-clear-symbolic"),
    Feature("discord", "Discord filter", "Only the Discord messages from the people and servers you pick, "
            "in the island.", "user-available-symbolic"),
    Feature("presence", "Discord music status", "Show the music you play (Deezer…) as \"Listening to\" "
            "on Discord.", "audio-x-generic-symbolic"),
    Feature("modes", "Modes", "Work, Focus, Night…: choose what reaches the island, switch in one click.",
            "view-paged-symbolic"),
)

BY_KEY = {f.key: f for f in CATALOG}

PRESETS: dict[str, tuple[str, ...]] = {
    "essentials": ("mixer", "monitor", "clipboard", "keepawake", "modes"),
    "developer": ("monitor", "ports", "processes", "clipboard", "snippets", "urlcleaner"),
    "everything": tuple(f.key for f in CATALOG),
}


def normalize(keys) -> list[str]:
    """Known keys only, in catalog order, without duplicates."""
    wanted = set(keys)
    return [f.key for f in CATALOG if f.key in wanted]
