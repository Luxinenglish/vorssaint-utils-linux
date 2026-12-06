# SPDX-License-Identifier: GPL-3.0-or-later
"""Open every page and the tray menu under tools/headless.sh; optionally save PNGs.

Run through `tools/headless.sh python3 tests/gui_smoke.py [OUTDIR]`. Exits non
zero when a page raises or the tray never registers with the (fake) host.
"""

import os
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TRAYKIT_HOME", tempfile.mkdtemp(prefix="traykit-gui-"))

from gi.repository import Gio, GLib  # noqa: E402

from traykit.core import features  # noqa: E402
from traykit.ui import app as A  # noqa: E402
from traykit.ui.app import Gtk  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
errors: list[str] = []
registered: list[str] = []
island_replies: list = []
WATCHER_XML = """<node><interface name="org.kde.StatusNotifierWatcher">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
</interface></node>"""


def fake_watcher() -> None:
    """Stand in for the desktop's tray host on the private bus."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    iface = Gio.DBusNodeInfo.new_for_xml(WATCHER_XML).interfaces[0]

    def call(_c, _s, _p, _i, _m, params, inv):
        registered.append(params.unpack()[0])
        inv.return_value(None)
    bus.register_object("/StatusNotifierWatcher", iface, call, None, None)
    Gio.bus_own_name_on_connection(bus, "org.kde.StatusNotifierWatcher", Gio.BusNameOwnerFlags.NONE, None, None)


def shoot(win, name: str) -> None:
    if OUT is None:
        return
    from gi.repository import Graphene
    w, h = win.get_width(), win.get_height()
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(snap, w, h)
    node = snap.to_node()
    if node is not None:
        win.get_renderer().render_texture(node, Graphene.Rect().init(0, 0, w, h)).save_to_png(
            str(OUT / f"{name}.png"))


class Smoke(A.TraykitApp):
    def do_command_line(self, _cl):
        # Broadway runs no frame clock without a browser attached, so a crossfade
        # would never finish and the captures would show the previous page.
        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
        self.ctx.settings.apply_preset("everything")
        self.ctx.history.add("https://example.com/?utm_source=x&id=1")
        self.ctx.snippets.add("Signature", "Regards — {date}")
        self.ctx.notify("features")
        self.open_window()
        pages = iter([f.key for f in features.CATALOG] + ["features"])

        def step():
            try:
                key = next(pages)
            except StopIteration:
                self.quit()
                return False
            self.window.present_page(key)
            GLib.timeout_add(700, lambda: (shoot(self.window, key), step()) and False)
            return False
        GLib.timeout_add(500, step)
        self._ask_island()
        return 0

    def _ask_island(self):
        """Call the island D-Bus interface as the GNOME Shell extension would."""
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        def done(conn, result):
            try:
                island_replies.append(conn.call_finish(result).unpack()[0])
            except GLib.Error as exc:
                errors.append(f"island D-Bus call failed: {exc.message}")
        bus.call(A.APP_ID, "/io/github/luxinenglish/Traykit", "io.github.luxinenglish.Traykit.Island",
                 "RecentCopies", GLib.Variant("(i)", (5,)), None, Gio.DBusCallFlags.NONE, 3000, None, done)


def hook(t, v, tb):
    errors.append("".join(traceback.format_exception(t, v, tb)))
    sys.__excepthook__(t, v, tb)


sys.excepthook = hook
if OUT:
    OUT.mkdir(parents=True, exist_ok=True)
fake_watcher()
Smoke().run(["traykit"])
if not registered:
    errors.append("tray icon never registered")
if not island_replies or not island_replies[0] or "example.com" not in island_replies[0][0]:
    errors.append(f"island RecentCopies returned {island_replies}")
print(f"gui smoke: {len(errors)} error(s), tray registered as {registered}, island said {island_replies}")
sys.exit(1 if errors else 0)
