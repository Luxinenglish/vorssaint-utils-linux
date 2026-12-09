# SPDX-License-Identifier: GPL-3.0-or-later
"""Modes: named sets of rules (what reaches the island, keep awake) switched from the island.

A mode is a plain dict kept in the settings under ``modes.list``; ``modes.active``
holds the id of the one that is on, or "" for none. The island reads them over
D-Bus and does the filtering itself, so the rules apply to every message it shows.
"""

from __future__ import annotations

import json
import re
import uuid

# What reaches the island while the mode is on.
NOTIFY_ALL = "all"        # everything, as without a mode
NOTIFY_ALLOWED = "allowed"  # only the apps listed in the mode
NOTIFY_NONE = "none"      # nothing drops down; messages still wait in the card
NOTIFY_CHOICES = (NOTIFY_ALL, NOTIFY_ALLOWED, NOTIFY_NONE)

# (icon name, label) pairs offered when making a mode: icons every GNOME theme has.
ICONS: tuple[tuple[str, str], ...] = (
    ("computer-symbolic", "Work"),
    ("weather-clear-night-symbolic", "Night"),
    ("notifications-disabled-symbolic", "Silent"),
    ("audio-headphones-symbolic", "Music"),
    ("input-gaming-symbolic", "Games"),
    ("x-office-calendar-symbolic", "Meeting"),
    ("emblem-documents-symbolic", "Study"),
    ("face-smile-symbolic", "Personal"),
    ("starred-symbolic", "Star"),
)
DEFAULT_ICON = ICONS[0][0]
_ICON_NAMES = {name for name, _ in ICONS}
_ID = re.compile(r"^[a-z0-9]{1,32}$")


def new(name: str, icon: str = DEFAULT_ICON) -> dict:
    """A fresh mode that lets everything through: the caller adds the rules."""
    return normalize({"id": uuid.uuid4().hex[:12], "name": name, "icon": icon})


def normalize(mode: dict) -> dict:
    """A mode with every key, sane values only (settings files can be edited by hand)."""
    name = " ".join(str(mode.get("name") or "").split())[:30] or "Mode"
    icon = mode.get("icon") if mode.get("icon") in _ICON_NAMES else DEFAULT_ICON
    notify = mode.get("notifications") if mode.get("notifications") in NOTIFY_CHOICES else NOTIFY_ALL
    apps = []
    for app in mode.get("apps") or []:
        app = " ".join(str(app).split())[:40]
        if app and app.lower() not in (a.lower() for a in apps):
            apps.append(app)
    mode_id = str(mode.get("id") or "")
    return {"id": mode_id if _ID.match(mode_id) else uuid.uuid4().hex[:12], "name": name, "icon": icon,
            "notifications": notify, "apps": apps, "keep_awake": bool(mode.get("keep_awake"))}


def all_modes(settings) -> list[dict]:
    return [normalize(m) for m in settings.get("modes.list") or [] if isinstance(m, dict)]


def find(settings, key: str) -> dict | None:
    """A mode by id, or by name (any case), as people type it on the command line."""
    key = (key or "").strip()
    for mode in all_modes(settings):
        if mode["id"] == key or mode["name"].lower() == key.lower():
            return mode
    return None


def active(settings) -> dict | None:
    current = settings.get("modes.active") or ""
    return next((m for m in all_modes(settings) if m["id"] == current), None)


def save(settings, mode: dict) -> dict:
    """Add the mode, or replace the one with its id."""
    mode = normalize(mode)
    modes = all_modes(settings)
    for i, m in enumerate(modes):
        if m["id"] == mode["id"]:
            modes[i] = mode
            break
    else:
        modes.append(mode)
    settings.set("modes.list", modes)
    return mode


def remove(settings, mode_id: str) -> None:
    settings.set("modes.list", [m for m in all_modes(settings) if m["id"] != mode_id])
    if settings.get("modes.active") == mode_id:
        settings.set("modes.active", "")


def allows(mode: dict | None, app: str) -> bool:
    """Whether a message from this app drops down while the mode is on."""
    if not mode or mode["notifications"] == NOTIFY_ALL:
        return True
    if mode["notifications"] == NOTIFY_NONE:
        return False
    return (app or "").strip().lower() in (a.lower() for a in mode["apps"])


def for_island(settings) -> str:
    """The JSON the island reads: every mode and which one is on."""
    current = active(settings)
    return json.dumps({"active": current["id"] if current else "", "modes": all_modes(settings)})
