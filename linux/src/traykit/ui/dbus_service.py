# SPDX-License-Identifier: GPL-3.0-or-later
"""The D-Bus interface the GNOME Shell island (and scripts) use to reach Traykit.

Exported on the application's own bus name (io.github.luxinenglish.Traykit) at
/io/github/luxinenglish/Traykit, interface io.github.luxinenglish.Traykit.Island.
"""

from __future__ import annotations

from gi.repository import Gio, GLib

from traykit.core import modes, urlclean
from traykit.services import clipboard
from traykit.services.runner import CommandError

OBJECT_PATH = "/io/github/luxinenglish/Traykit"
INTERFACE = "io.github.luxinenglish.Traykit.Island"

XML = f"""
<node>
  <interface name="{INTERFACE}">
    <property name="KeepAwake" type="b" access="read"/>
    <property name="MicMuted" type="b" access="read"/>
    <property name="Features" type="as" access="read"/>
    <property name="DiscordFilter" type="b" access="read"/>
    <!-- JSON: active (a mode id or empty) and modes (id, name, icon, notifications, apps, keep_awake) -->
    <property name="Modes" type="s" access="read"/>
    <method name="SetMode"><arg type="s" direction="in" name="id"/></method>
    <!-- The island's current track: player, title, artist, album, art, url (s),
         length, position (x, microseconds), playing (b). An empty title: nothing plays. -->
    <method name="NowPlaying"><arg type="a{{sv}}" direction="in" name="track"/></method>
    <method name="SetKeepAwake"><arg type="b" direction="in"/></method>
    <method name="ToggleMicMute"><arg type="b" direction="out"/></method>
    <method name="NextOutput"><arg type="s" direction="out"/></method>
    <method name="RecentCopies">
      <arg type="i" direction="in" name="limit"/><arg type="as" direction="out"/>
    </method>
    <method name="CopyRecent"><arg type="i" direction="in"/></method>
    <method name="CleanClipboardLink"><arg type="s" direction="out"/></method>
    <method name="OpenWindow"><arg type="s" direction="in" name="page"/></method>
    <method name="ReloadSettings"/>
    <signal name="Changed"><arg type="s" name="what"/></signal>
  </interface>
</node>
"""


class IslandService:
    def __init__(self, app):
        self.app = app
        self.ctx = app.ctx
        self._conn: Gio.DBusConnection | None = None
        self._reg = 0
        self._mic_muted = False

    def register(self, connection: Gio.DBusConnection) -> None:
        iface = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        self._conn = connection
        self._reg = connection.register_object(OBJECT_PATH, iface, self._call, self._get, None)
        self.ctx.listeners.append(self._changed)

    def unregister(self) -> None:
        if self._conn and self._reg:
            self._conn.unregister_object(self._reg)
        self._reg = 0

    def _changed(self, what: str) -> None:
        if not (self._conn and self._reg):
            return
        changed = {"KeepAwake": GLib.Variant("b", self.ctx.keepawake.active),
                   "MicMuted": GLib.Variant("b", self._mic_muted),
                   "Features": GLib.Variant("as", self.ctx.settings.data["installed"]),
                   "DiscordFilter": GLib.Variant("b", self._discord_filter()),
                   "Modes": GLib.Variant("s", modes.for_island(self.ctx.settings))}
        self._conn.emit_signal(None, OBJECT_PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                               GLib.Variant("(sa{sv}as)", (INTERFACE, changed, [])))
        self._conn.emit_signal(None, OBJECT_PATH, INTERFACE, "Changed", GLib.Variant("(s)", (what,)))

    def _get(self, _c, _s, _p, _i, prop):
        if prop == "KeepAwake":
            return GLib.Variant("b", self.ctx.keepawake.active)
        if prop == "MicMuted":
            return GLib.Variant("b", self._mic_muted)
        if prop == "Features":
            return GLib.Variant("as", self.ctx.settings.data["installed"])
        if prop == "DiscordFilter":
            return GLib.Variant("b", self._discord_filter())
        if prop == "Modes":
            return GLib.Variant("s", modes.for_island(self.ctx.settings))
        return None

    def _discord_filter(self) -> bool:
        """True while Traykit forwards the chosen Discord messages and hides the others."""
        d = self.ctx.discord
        return bool(d and d.connected and not self.ctx.settings.get("discord.show_others"))

    def _call(self, _c, _s, _p, _i, method, params, inv):
        ctx = self.ctx
        try:
            if method == "SetKeepAwake":
                (on,) = params.unpack()
                if on:
                    ctx.keepawake.start(ctx.settings.get("keepawake.mode"))
                else:
                    ctx.keepawake.stop()
                ctx.notify("keepawake")
                inv.return_value(None)
            elif method == "ToggleMicMute":
                self._mic_muted = ctx.mixer.toggle_mic_mute()
                ctx.notify("mic")
                inv.return_value(GLib.Variant("(b)", (self._mic_muted,)))
            elif method == "NextOutput":
                inv.return_value(GLib.Variant("(s)", (ctx.mixer.cycle_output() or "",)))
            elif method == "RecentCopies":
                (limit,) = params.unpack()
                texts = [e.text[:500] for e in ctx.history.entries[: max(0, limit)]]
                inv.return_value(GLib.Variant("(as)", (texts,)))
            elif method == "CopyRecent":
                (index,) = params.unpack()
                if 0 <= index < len(ctx.history.entries):
                    clipboard.write_text(ctx.history.entries[index].text)
                inv.return_value(None)
            elif method == "CleanClipboardLink":
                result = urlclean.clean(clipboard.read_text() or "", ctx.url_rules())
                if result and result.removed:
                    clipboard.write_text(result.url)
                inv.return_value(GLib.Variant("(s)", (", ".join(result.removed) if result else "",)))
            elif method == "OpenWindow":
                (page,) = params.unpack()
                GLib.idle_add(lambda: self.app.open_window(page or None) and False)
                inv.return_value(None)
            elif method == "SetMode":
                (mode_id,) = params.unpack()
                ctx.set_mode(mode_id)
                inv.return_value(None)
            elif method == "NowPlaying":
                (track,) = params.unpack()
                ctx.now_playing = track if track.get("title") else None
                if ctx.presence:
                    ctx.presence.update(ctx.now_playing)
                ctx.notify("now-playing")
                inv.return_value(None)
            elif method == "ReloadSettings":
                ctx.settings.reload()
                ctx.notify("modes")
                ctx.notify("features")
                ctx.notify("discord-settings")
                ctx.notify("presence")
                inv.return_value(None)
            else:
                inv.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)
        except (CommandError, OSError, ValueError) as exc:
            inv.return_dbus_error(f"{INTERFACE}.Failed", str(exc))
