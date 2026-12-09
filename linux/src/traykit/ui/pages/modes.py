# SPDX-License-Identifier: GPL-3.0-or-later
"""Modes: make them here, switch them with one click in the island (or the tray)."""

from __future__ import annotations

from gi.repository import Adw, Gtk

from traykit.core import modes
from traykit.ui.pages.base import Page, clear, icon_button

HELP = ("A mode decides what drops down from the island while it is on, and can keep the "
        "computer awake. Messages it holds back still wait in the island's card. Switch modes "
        "with the buttons under Awake and Mic in the island, or from the tray.")
APPS_HINT = "App names as notifications show them, comma separated: Discord, Claude, Slack…"
NOTIFY_LABELS = (("Everything", modes.NOTIFY_ALL), ("Only the apps below", modes.NOTIFY_ALLOWED),
                 ("Nothing", modes.NOTIFY_NONE))


class ModesPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx, "Modes")
        new = self.group("New mode", HELP)
        self.name = Adw.EntryRow(title="Name (Work, Focus, Night…)", show_apply_button=True)
        self.name.connect("apply", self._create)
        new.add(self.name)
        self.list = self.group("Your modes")
        self.rows: list = []
        self._quiet = False
        ctx.listeners.append(lambda what: what == "modes" and not self._quiet and self.refresh())
        self.refresh()

    # Changes -------------------------------------------------------------
    def _save(self, mode: dict) -> None:
        self._quiet = True  # keep the row being edited open
        try:
            modes.save(self.ctx.settings, mode)
            self.ctx.notify("modes")
        finally:
            self._quiet = False

    def _create(self, row):
        name = row.get_text().strip()
        if not name:
            return
        if modes.find(self.ctx.settings, name):
            self.ctx.toast(f"{name} already exists")
            return
        mode = modes.new(name)
        modes.save(self.ctx.settings, mode)
        row.set_text("")
        self.ctx.notify("modes")
        self._open = mode["id"]
        self.refresh()

    def _remove(self, mode):
        modes.remove(self.ctx.settings, mode["id"])
        self.ctx.notify("modes")
        self.refresh()

    def _switch(self, mode, on):
        self.ctx.set_mode(mode["id"] if on else "")

    # Rows ------------------------------------------------------------------
    def _row(self, mode: dict, is_on: bool) -> Adw.ExpanderRow:
        row = Adw.ExpanderRow(title=mode["name"], subtitle=self._summary(mode))
        row.add_prefix(Gtk.Image(icon_name=mode["icon"]))
        on = Gtk.Switch(active=is_on, valign=Gtk.Align.CENTER, tooltip_text="Turn this mode on")
        on.connect("notify::active", lambda sw, _p: sw.get_active() != is_on and self._switch(mode, sw.get_active()))
        row.add_suffix(on)
        row.set_expanded(getattr(self, "_open", None) == mode["id"])

        name = Adw.EntryRow(title="Name", show_apply_button=True)
        name.set_text(mode["name"])
        name.connect("apply", lambda r: self._edit(mode, row, name=r.get_text()))
        row.add_row(name)

        icons = Adw.ComboRow(title="Icon", model=Gtk.StringList.new([label for _, label in modes.ICONS]))
        names = [n for n, _ in modes.ICONS]
        icons.set_selected(names.index(mode["icon"]) if mode["icon"] in names else 0)
        icons.connect("notify::selected", lambda r, _p: self._edit(mode, row, icon=names[r.get_selected()]))
        row.add_row(icons)

        notify = Adw.ComboRow(title="What drops down", model=Gtk.StringList.new([lbl for lbl, _ in NOTIFY_LABELS]))
        values = [v for _, v in NOTIFY_LABELS]
        notify.set_selected(values.index(mode["notifications"]))
        apps = Adw.EntryRow(title="Allowed apps", show_apply_button=True, tooltip_text=APPS_HINT)
        apps.set_text(", ".join(mode["apps"]))
        apps.set_visible(mode["notifications"] == modes.NOTIFY_ALLOWED)
        notify.connect("notify::selected", lambda r, _p: (
            apps.set_visible(values[r.get_selected()] == modes.NOTIFY_ALLOWED),
            self._edit(mode, row, notifications=values[r.get_selected()])))
        apps.connect("apply", lambda r: self._edit(mode, row, apps=[a for a in r.get_text().split(",")]))
        row.add_row(notify)
        row.add_row(apps)

        awake = Adw.SwitchRow(title="Keep the computer awake", active=mode["keep_awake"])
        awake.connect("notify::active", lambda r, _p: self._edit(mode, row, keep_awake=r.get_active()))
        row.add_row(awake)

        delete = Adw.ActionRow(title="Delete this mode")
        delete.add_suffix(icon_button("user-trash-symbolic", "Delete", self._remove, mode))
        row.add_row(delete)
        return row

    def _edit(self, mode: dict, row: Adw.ExpanderRow, **changes) -> None:
        mode.update(changes)
        saved = modes.save(self.ctx.settings, mode)
        mode.update(saved)
        row.set_title(saved["name"])
        row.set_subtitle(self._summary(saved))
        self._quiet = True
        try:
            self.ctx.notify("modes")
        finally:
            self._quiet = False

    @staticmethod
    def _summary(mode: dict) -> str:
        rule = {modes.NOTIFY_ALL: "Everything drops down", modes.NOTIFY_NONE: "Nothing drops down",
                modes.NOTIFY_ALLOWED: "Only " + (", ".join(mode["apps"]) or "the apps you list")}[mode["notifications"]]
        return rule + (" · keeps awake" if mode["keep_awake"] else "")

    def refresh(self) -> None:
        clear(self.list, self.rows)
        current = modes.active(self.ctx.settings)
        all_modes = modes.all_modes(self.ctx.settings)
        for mode in all_modes:
            row = self._row(mode, bool(current and current["id"] == mode["id"]))
            self.list.add(row)
            self.rows.append(row)
        if not all_modes:
            empty = Adw.ActionRow(title="No mode yet", subtitle="Type a name above and press Enter")
            self.list.add(empty)
            self.rows.append(empty)
