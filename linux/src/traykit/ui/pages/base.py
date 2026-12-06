# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gtk

from traykit.ui.context import Context


class Page(Gtk.Box):
    """A scrolling preferences-style page. `refresh` runs every `interval` seconds while visible."""

    interval: float | None = None

    def __init__(self, ctx: Context, title: str):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.ctx = ctx
        self.title = title
        self.page = Adw.PreferencesPage()
        self.append(self.page)
        self.page.set_vexpand(True)

    def group(self, title: str = "", description: str = "") -> Adw.PreferencesGroup:
        g = Adw.PreferencesGroup(title=title, description=description)
        self.page.add(g)
        return g

    def refresh(self) -> None:  # pragma: no cover - overridden
        pass


def clear(group: Adw.PreferencesGroup, rows: list) -> None:
    for row in rows:
        group.remove(row)
    rows.clear()


def icon_button(icon: str, tooltip: str, callback, *args) -> Gtk.Button:
    b = Gtk.Button(icon_name=icon, tooltip_text=tooltip, valign=Gtk.Align.CENTER)
    b.add_css_class("flat")
    b.connect("clicked", lambda *_: callback(*args))
    return b


def bar(fraction: float) -> Gtk.LevelBar:
    lb = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER, width_request=140)
    lb.set_value(max(0.0, min(1.0, fraction)))
    return lb
