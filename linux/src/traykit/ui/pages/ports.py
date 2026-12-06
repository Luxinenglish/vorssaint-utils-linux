# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os

from gi.repository import Adw, GLib, Gtk

from traykit.services import ports, processes
from traykit.services.runner import CommandError
from traykit.ui.pages.base import Page, clear, icon_button


class PortsPage(Page):
    interval = 3.0

    def __init__(self, ctx):
        super().__init__(ctx, "Port manager")
        opts = self.group()
        self.udp = Adw.SwitchRow(title="Include UDP")
        self.udp.connect("notify::active", lambda *_: self.refresh())
        opts.add(self.udp)
        self.list_group = self.group("Listening", "Processes owned by other users show no name without root.")
        self.rows = []
        self._last = None

    def refresh(self) -> None:
        try:
            found = ports.listeners(include_udp=self.udp.get_active())
        except CommandError as exc:
            self.list_group.set_description(str(exc))
            return
        if found == self._last:
            return
        self._last = found
        clear(self.list_group, self.rows)
        if not found:
            row = Adw.ActionRow(title="Nothing is listening")
            self.list_group.add(row)
            self.rows.append(row)
        for p in found:
            scope = "this computer only" if p.is_local_only else "the network"
            row = Adw.ActionRow(title=f"{p.port}  ·  {GLib.markup_escape_text(p.process or 'unknown')}",
                                subtitle=f"{p.protocol.upper()} on {p.address} · reachable from {scope}")
            if p.pid:
                row.add_suffix(Gtk.Label(label=f"PID {p.pid}", css_classes=["dim-label"]))
                owner = processes.read_process(p.pid)
                if owner and owner.uid == os.getuid():
                    row.add_suffix(icon_button("process-stop-symbolic", "Stop this process", self._stop, p.pid))
            self.list_group.add(row)
            self.rows.append(row)

    def _stop(self, pid: int) -> None:
        try:
            processes.terminate(pid)
            self.ctx.toast(f"Asked process {pid} to quit")
        except (PermissionError, ProcessLookupError) as exc:
            self.ctx.toast(str(exc))
        self._last = None
        GLib.timeout_add(500, lambda: self.refresh() and False)
