# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os

from gi.repository import Adw, GLib, Gtk

from traykit.services import processes, sysmon
from traykit.ui.pages.base import Page, clear, icon_button


class ProcessesPage(Page):
    interval = 2.0

    def __init__(self, ctx):
        super().__init__(ctx, "Processes")
        self.sampler = processes.ProcessSampler()
        opts = self.group()
        self.sort = Adw.ComboRow(title="Sort by", model=Gtk.StringList.new(["Memory", "Processor"]))
        self.sort.connect("notify::selected", lambda *_: self.refresh())
        opts.add(self.sort)
        self.mine = Adw.SwitchRow(title="Only my processes", active=True)
        self.mine.connect("notify::active", lambda *_: self.refresh())
        opts.add(self.mine)
        self.list_group = self.group("Heaviest")
        self.rows = []

    def refresh(self) -> None:
        uid = os.getuid() if self.mine.get_active() else None
        procs = self.sampler.sample(only_uid=uid)
        by = "memory" if self.sort.get_selected() == 0 else "cpu"
        clear(self.list_group, self.rows)
        for p in processes.top(procs, by=by, limit=20):
            row = Adw.ActionRow(title=GLib.markup_escape_text(p.name),
                                subtitle=GLib.markup_escape_text(p.command[:120]), subtitle_lines=1)
            row.add_suffix(Gtk.Label(label=f"{p.cpu_percent:.0f}%  ·  {sysmon.human_bytes(p.rss)}",
                                     css_classes=["numeric"]))
            if p.uid == os.getuid() and p.pid != os.getpid():
                row.add_suffix(icon_button("process-stop-symbolic", "Quit", self._kill, p.pid, False))
                row.add_suffix(icon_button("edit-delete-symbolic", "Force quit", self._kill, p.pid, True))
            self.list_group.add(row)
            self.rows.append(row)

    def _kill(self, pid: int, force: bool) -> None:
        try:
            processes.terminate(pid, force=force)
            self.ctx.toast(("Force quit " if force else "Asked to quit: ") + str(pid))
        except (PermissionError, ProcessLookupError) as exc:
            self.ctx.toast(str(exc))
