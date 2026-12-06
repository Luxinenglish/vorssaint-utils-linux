# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, Gtk

from traykit.services.runner import CommandError
from traykit.ui.pages.base import Page

MODES = [
    ("idle", "Keep the screen on", "No dimming, no screen lock."),
    ("system", "Keep the computer running", "Also prevents automatic suspend."),
    ("lid", "Keep running with the lid closed", "Also ignores the laptop lid switch."),
]
DURATIONS = [("Until I turn it off", None), ("15 minutes", 15), ("1 hour", 60), ("2 hours", 120),
             ("5 hours", 300)]


class KeepAwakePage(Page):
    interval = 5.0

    def __init__(self, ctx):
        super().__init__(ctx, "Keep awake")
        g = self.group()
        self.switch = Adw.SwitchRow(title="Keep awake", subtitle="Off")
        self.switch.connect("notify::active", self._toggled)
        g.add(self.switch)
        self.mode = Adw.ComboRow(title="What to prevent", model=Gtk.StringList.new([m[1] for m in MODES]))
        current = ctx.settings.get("keepawake.mode")
        self.mode.set_selected(next((i for i, m in enumerate(MODES) if m[0] == current), 0))
        self.mode.connect("notify::selected", self._mode_changed)
        g.add(self.mode)
        self.duration = Adw.ComboRow(title="For", model=Gtk.StringList.new([d[0] for d in DURATIONS]))
        g.add(self.duration)
        self._syncing = False
        ctx.listeners.append(lambda what: what == "keepawake" and self.refresh())

    def _mode_key(self) -> str:
        return MODES[self.mode.get_selected()][0]

    def _mode_changed(self, *_):
        self.ctx.settings.set("keepawake.mode", self._mode_key())
        if self.ctx.keepawake.active:
            self._start()

    def _start(self):
        try:
            self.ctx.keepawake.start(self._mode_key(), DURATIONS[self.duration.get_selected()][1])
        except CommandError as exc:
            self.ctx.toast(str(exc))
        self.ctx.notify("keepawake")

    def _toggled(self, row, _p):
        if self._syncing:
            return
        if row.get_active():
            self._start()
        else:
            self.ctx.keepawake.stop()
            self.ctx.notify("keepawake")

    def refresh(self) -> None:
        ka = self.ctx.keepawake
        self._syncing = True
        self.switch.set_active(ka.active)
        self._syncing = False
        if not ka.active:
            self.switch.set_subtitle("Off")
            return
        left = ka.remaining()
        label = next(m[2] for m in MODES if m[0] == ka.mode)
        if left is not None:
            label += f"  ·  {int(left // 60) + 1} min left"
        self.switch.set_subtitle(label)
