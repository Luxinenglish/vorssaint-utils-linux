# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import threading

from gi.repository import Adw, GLib, Gtk

from traykit.services import cleaner
from traykit.services.sysmon import human_bytes
from traykit.ui.pages.base import Page, clear


class CleanerPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx, "Cleaner")
        self.list_group = self.group("Space you can reclaim",
                                     "Only caches and the trash are touched. Apps rebuild caches as needed.")
        self.scan_btn = Gtk.Button(label="Scan", valign=Gtk.Align.CENTER)
        self.scan_btn.connect("clicked", lambda *_: self.refresh())
        self.list_group.set_header_suffix(self.scan_btn)
        self.rows = []
        self._busy = False

    def refresh(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.scan_btn.set_sensitive(False)
        self.list_group.set_description("Scanning…")

        def work():
            found = cleaner.scan()
            GLib.idle_add(self._show, found)
        threading.Thread(target=work, daemon=True).start()

    def _show(self, found):
        self._busy = False
        self.scan_btn.set_sensitive(True)
        total = sum(t.size for t in found)
        self.list_group.set_description(f"{human_bytes(total)} found in caches and the trash.")
        clear(self.list_group, self.rows)
        for t in found:
            row = Adw.ActionRow(title=t.title, subtitle=GLib.markup_escape_text(str(t.path)))
            btn = Gtk.Button(label=f"Free {human_bytes(t.size)}", valign=Gtk.Align.CENTER,
                             css_classes=["destructive-action"] if t.key == "trash" else [])
            btn.connect("clicked", lambda _b, target=t: self._empty(target))
            row.add_suffix(btn)
            self.list_group.add(row)
            self.rows.append(row)
        return False

    def _empty(self, target):
        try:
            freed = cleaner.empty(target)
            self.ctx.toast(f"{target.title}: {human_bytes(freed)} freed")
        except PermissionError as exc:
            self.ctx.toast(str(exc))
        self.refresh()
