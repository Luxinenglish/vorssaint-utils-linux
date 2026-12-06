# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, GLib, Gtk

from traykit.services import sysmon
from traykit.ui.pages.base import Page, bar, clear

hb = sysmon.human_bytes


class Graph(Gtk.DrawingArea):
    """A small line graph of the last minute."""

    def __init__(self, maximum: float | None = 100.0):
        super().__init__(valign=Gtk.Align.CENTER)
        self.set_size_request(240, 44)
        self.values: list[float] = []
        self.maximum = maximum
        self.set_draw_func(self._draw)

    def update(self, values: list[float]) -> None:
        self.values = values
        self.queue_draw()

    def _draw(self, area, cr, width, height):
        color = area.get_color()
        cr.set_source_rgba(color.red, color.green, color.blue, 0.06)
        cr.rectangle(0, 0, width, height)
        cr.fill()
        if len(self.values) < 2:
            return
        top = self.maximum or max(max(self.values), 1.0)
        step = width / (sysmon.Monitor.HISTORY - 1)
        x0 = width - step * (len(self.values) - 1)
        cr.set_source_rgba(color.red, color.green, color.blue, 0.15)
        cr.move_to(x0, height)
        for i, v in enumerate(self.values):
            cr.line_to(x0 + i * step, height - height * min(v / top, 1.0))
        cr.line_to(width, height)
        cr.close_path()
        cr.fill()
        cr.set_source_rgba(color.red, color.green, color.blue, 0.8)
        cr.set_line_width(1.5)
        for i, v in enumerate(self.values):
            y = height - height * min(v / top, 1.0)
            (cr.move_to if i == 0 else cr.line_to)(x0 + i * step, y)
        cr.stroke()


class MonitorPage(Page):
    interval = 2.0

    def __init__(self, ctx):
        super().__init__(ctx, "System monitor")
        self.monitor = sysmon.Monitor()
        g = self.group("Activity")
        self.cpu_row, self.cpu_graph = self._graph_row(g, "Processor", Graph())
        self.mem_row, self.mem_graph = self._graph_row(g, "Memory", Graph())
        self.net_row, self.net_graph = self._graph_row(g, "Network", Graph(maximum=None))
        self.temp_group = self.group("Temperatures")
        self.disk_group = self.group("Disks")
        self.power_group = self.group("Power")
        self.cores_group = self.group("Processor cores")
        self.temp_rows, self.disk_rows, self.power_rows, self.core_rows = [], [], [], []

    def _graph_row(self, group, title, graph):
        row = Adw.ActionRow(title=title)
        row.add_suffix(graph)
        group.add(row)
        return row, graph

    def refresh(self) -> None:
        s = self.monitor.sample()
        self.cpu_row.set_subtitle(f"{s.cpu.get('cpu', 0):.0f}%  ·  load {s.load[0]:.2f}  ·  "
                                  f"up {self._uptime(s.uptime)}")
        self.cpu_graph.update(s.history["cpu"])
        swap = f"  ·  swap {hb(s.memory.swap_used)}" if s.memory.swap_total else ""
        self.mem_row.set_subtitle(f"{hb(s.memory.used)} of {hb(s.memory.total)} ({s.memory.percent:.0f}%){swap}")
        self.mem_graph.update(s.history["memory"])
        rx = sum(r for r, _ in s.net_rates.values())
        tx = sum(t for _, t in s.net_rates.values())
        self.net_row.set_subtitle(f"↓ {hb(rx, '/s')}   ↑ {hb(tx, '/s')}")
        self.net_graph.update([a + b for a, b in zip(s.history["rx"], s.history["tx"], strict=False)])

        clear(self.temp_group, self.temp_rows)
        hottest: dict[str, sysmon.Sensor] = {}
        for t in s.temperatures:
            key = f"{t.chip} {t.label}"
            if key not in hottest or t.celsius > hottest[key].celsius:
                hottest[key] = t
        for t in sorted(hottest.values(), key=lambda x: -x.celsius)[:10]:
            row = Adw.ActionRow(title=GLib.markup_escape_text(t.label), subtitle=t.chip)
            row.add_suffix(Gtk.Label(label=f"{t.celsius:.0f} °C"))
            self.temp_group.add(row)
            self.temp_rows.append(row)
        self.temp_group.set_visible(bool(self.temp_rows))

        clear(self.disk_group, self.disk_rows)
        for d in s.disks:
            row = Adw.ActionRow(title=GLib.markup_escape_text(d.mountpoint),
                                subtitle=f"{hb(d.free)} free of {hb(d.total)} · {d.fstype}")
            row.add_suffix(bar(d.percent / 100))
            self.disk_group.add(row)
            self.disk_rows.append(row)

        clear(self.power_group, self.power_rows)
        for b in s.batteries:
            watts = f" · {b.power_watts:.1f} W" if b.power_watts else ""
            row = Adw.ActionRow(title=f"Battery {b.name}", subtitle=f"{b.status}{watts}")
            row.add_suffix(Gtk.Label(label=f"{b.percent:.0f}%"))
            row.add_suffix(bar(b.percent / 100))
            self.power_group.add(row)
            self.power_rows.append(row)
        self.power_group.set_visible(bool(self.power_rows))

        clear(self.cores_group, self.core_rows)
        cores = sorted((k for k in s.cpu if k != "cpu"), key=lambda k: int(k[3:]))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8,
                           min_children_per_line=4, column_spacing=6, row_spacing=6)
        for k in cores:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.append(Gtk.Label(label=f"{k[3:]}: {s.cpu[k]:.0f}%", css_classes=["caption"]))
            lb = bar(s.cpu[k] / 100)
            lb.set_size_request(60, -1)
            box.append(lb)
            flow.append(box)
        holder = Adw.PreferencesRow(child=flow, activatable=False)
        flow.set_margin_top(8)
        flow.set_margin_bottom(8)
        flow.set_margin_start(8)
        flow.set_margin_end(8)
        self.cores_group.add(holder)
        self.core_rows.append(holder)

    @staticmethod
    def _uptime(seconds: float) -> str:
        minutes = int(seconds // 60)
        days, rem = divmod(minutes, 1440)
        hours, mins = divmod(rem, 60)
        return f"{days}d {hours}h" if days else f"{hours}h {mins:02d}m" if hours else f"{mins}m"
