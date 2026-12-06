# SPDX-License-Identifier: GPL-3.0-or-later
"""A fake MPRIS player for the off-screen island test: always "playing" one track."""

import sys

from gi.repository import Gio, GLib

ART = sys.argv[1] if len(sys.argv) > 1 else ""
XML = """<node>
<interface name="org.mpris.MediaPlayer2"><property name="Identity" type="s" access="read"/></interface>
<interface name="org.mpris.MediaPlayer2.Player">
  <property name="PlaybackStatus" type="s" access="read"/>
  <property name="Metadata" type="a{sv}" access="read"/>
  <property name="Position" type="x" access="read"/>
  <method name="PlayPause"/><method name="Next"/><method name="Previous"/>
</interface></node>"""
started = GLib.get_monotonic_time()


def get(_c, _s, _p, iface, prop):
    if prop == "Identity":
        return GLib.Variant("s", "Fake Player")
    if prop == "PlaybackStatus":
        return GLib.Variant("s", "Playing")
    if prop == "Position":
        return GLib.Variant("x", 83_000_000 + GLib.get_monotonic_time() - started)
    if prop == "Metadata":
        meta = {
            "mpris:trackid": GLib.Variant("o", "/track/1"),
            "xesam:title": GLib.Variant("s", "Midnight City"),
            "xesam:artist": GLib.Variant("as", ["M83"]),
            "xesam:album": GLib.Variant("s", "Hurry Up, We're Dreaming"),
            "mpris:length": GLib.Variant("x", 243_000_000),
        }
        if ART:
            meta["mpris:artUrl"] = GLib.Variant("s", ART)
        return GLib.Variant("a{sv}", meta)
    return None


def call(_c, _s, _p, _i, _m, _params, inv):
    inv.return_value(None)


bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
for iface in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
    bus.register_object("/org/mpris/MediaPlayer2", iface, call, get, None)
Gio.bus_own_name_on_connection(bus, "org.mpris.MediaPlayer2.fakeplayer", Gio.BusNameOwnerFlags.NONE, None, None)
GLib.MainLoop().run()
