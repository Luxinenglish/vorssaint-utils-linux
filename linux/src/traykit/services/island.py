# SPDX-License-Identifier: GPL-3.0-or-later
"""Post a message to the GNOME island, or to the desktop notifications when it is not there."""

from __future__ import annotations

import shutil
import subprocess

ISLAND_NAME = "io.github.luxinenglish.TraykitIsland"
ISLAND_PATH = "/io/github/luxinenglish/TraykitIsland"
ISLAND_IFACE = "io.github.luxinenglish.TraykitIsland"
KINDS = ("info", "done", "question", "warning", "error")
_FALLBACK_ICONS = {
    "info": "dialog-information",
    "done": "emblem-ok",
    "question": "dialog-question",
    "warning": "dialog-warning",
    "error": "dialog-error",
}


class NotifyError(RuntimeError):
    pass


def _clean(text: str, limit: int) -> str:
    text = " ".join((text or "").split()) if limit <= 120 else (text or "").strip()
    return text[:limit]


def send(title: str, body: str = "", kind: str = "info", app: str = "Claude") -> str:
    """Show the message; return where it went: "island" or "notification"."""
    title = _clean(title, 120)
    body = _clean(body, 1000)
    app = _clean(app, 40) or "Claude"
    if kind not in KINDS:
        kind = "info"
    if not title:
        raise NotifyError("a title is needed")
    try:
        from gi.repository import Gio, GLib
    except ImportError:
        return _notify_send(app, title, body, kind)
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error as exc:
        raise NotifyError(f"no session bus: {exc.message}") from exc
    try:
        bus.call_sync(ISLAND_NAME, ISLAND_PATH, ISLAND_IFACE, "Notify",
                      GLib.Variant("(ssss)", (app, title, body, kind)), None,
                      Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return "island"
    except GLib.Error:
        pass  # the island is not running: use a normal notification
    try:
        bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify",
                      GLib.Variant("(susssasa{sv}i)", (app, 0, _FALLBACK_ICONS[kind], title, body,
                                                       [], {}, -1)),
                      None, Gio.DBusCallFlags.NONE, 3000, None)
        return "notification"
    except GLib.Error as exc:
        raise NotifyError(f"could not show the notification: {exc.message}") from exc


def post(title: str, body: str = "", kind: str = "info", app: str = "Claude", icon: str = "",
         uri: str = "", sound: str = "") -> str:
    """Like send, with a picture (a local file), a link opened on click and a theme sound. Island only."""
    title = _clean(title, 120)
    if not title:
        raise NotifyError("a title is needed")
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        fields = {"app": GLib.Variant("s", _clean(app, 40) or "Claude"), "title": GLib.Variant("s", title),
                  "body": GLib.Variant("s", _clean(body, 1000)),
                  "kind": GLib.Variant("s", kind if kind in KINDS else "info"),
                  "icon": GLib.Variant("s", icon), "uri": GLib.Variant("s", uri), "sound": GLib.Variant("s", sound)}
        bus.call_sync(ISLAND_NAME, ISLAND_PATH, ISLAND_IFACE, "Post", GLib.Variant("(a{sv})", (fields,)),
                      None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return "island"
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 - an older island or none: plain message
        pass
    return send(title, body, kind, app)


def _notify_send(app: str, title: str, body: str, kind: str) -> str:
    if not shutil.which("notify-send"):
        raise NotifyError("neither PyGObject nor notify-send is available")
    subprocess.run(["notify-send", "--app-name", app, "--icon", _FALLBACK_ICONS[kind], "--", title, body],
                   check=True, timeout=5)
    return "notification"
