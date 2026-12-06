# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, GLib, Gtk

from traykit.services.runner import CommandError
from traykit.ui.pages.base import Page, clear, icon_button


class MixerPage(Page):
    interval = 2.0

    def __init__(self, ctx):
        super().__init__(ctx, "Volume mixer")
        self.out_group = self.group("Output")
        self.app_group = self.group("Apps", "Above 100% boosts quiet apps.")
        self.in_group = self.group("Microphone")
        self.out_rows, self.app_rows, self.in_rows = [], [], []
        self._signature = None
        self._dragging = False

    def _slider(self, value: int, on_change) -> Gtk.Scale:
        limit = self.ctx.mixer.boost_limit
        s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, limit, 1)
        s.set_value(value)
        s.set_hexpand(True)
        s.set_size_request(220, -1)
        s.set_valign(Gtk.Align.CENTER)
        s.add_mark(100, Gtk.PositionType.BOTTOM, None)
        s.set_draw_value(True)
        s.set_value_pos(Gtk.PositionType.RIGHT)
        s.set_format_value_func(lambda _s, v: f"{v:.0f}%")
        pending = {"id": 0}

        def changed(scale):
            if pending["id"]:
                GLib.source_remove(pending["id"])

            def apply():
                pending["id"] = 0
                self._safe(on_change, int(scale.get_value()))
                return False
            pending["id"] = GLib.timeout_add(60, apply)
        s.connect("value-changed", changed)
        return s

    def _safe(self, fn, *args):
        try:
            fn(*args)
        except CommandError as exc:
            self.ctx.toast(str(exc))

    def refresh(self) -> None:
        m = self.ctx.mixer
        try:
            outputs, streams, inputs = m.outputs(), m.streams(), m.inputs()
        except CommandError as exc:
            self.out_group.set_description(f"Audio unavailable: {exc}")
            return
        signature = (outputs, streams, inputs)
        if signature == self._signature:
            return
        self._signature = signature
        # Only rebuild when something changed, so sliders under the pointer don't jump.
        clear(self.out_group, self.out_rows)
        clear(self.app_group, self.app_rows)
        clear(self.in_group, self.in_rows)

        default = next((d for d in outputs if d.is_default), None)
        if default:
            row = Adw.ActionRow(title=default.description, subtitle="Default output")
            row.add_suffix(self._slider(default.volume, lambda v: m.set_output_volume(default.name, v)))
            row.add_suffix(self._mute_button(default.muted, lambda on: m.set_output_mute(default.name, on)))
            self.out_group.add(row)
            self.out_rows.append(row)
        if len(outputs) > 1:
            model = Gtk.StringList.new([d.description for d in outputs])
            combo = Adw.ComboRow(title="Play through", model=model)
            combo.set_selected(next((i for i, d in enumerate(outputs) if d.is_default), 0))
            combo.connect("notify::selected", lambda c, _p: self._choose_output(outputs[c.get_selected()]))
            self.out_group.add(combo)
            self.out_rows.append(combo)

        if not streams:
            row = Adw.ActionRow(title="Nothing is playing")
            self.app_group.add(row)
            self.app_rows.append(row)
        names = {d.index: d.description for d in outputs}
        for st in streams:
            row = Adw.ActionRow(title=GLib.markup_escape_text(st.app),
                                subtitle=GLib.markup_escape_text(
                                    st.title + (f"  ·  {names[st.sink]}" if len(outputs) > 1 and st.sink in names
                                                else "")))
            row.add_prefix(Gtk.Image(icon_name=st.icon or "audio-x-generic-symbolic", pixel_size=24))
            row.add_suffix(self._slider(st.volume, lambda v, i=st.index: m.set_stream_volume(i, v)))
            row.add_suffix(self._mute_button(st.muted, lambda on, i=st.index: m.set_stream_mute(i, on)))
            if len(outputs) > 1:
                menu = Gtk.MenuButton(icon_name="audio-card-symbolic", valign=Gtk.Align.CENTER,
                                      tooltip_text="Send this app to another output")
                menu.add_css_class("flat")
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                pop = Gtk.Popover(child=box)
                for d in outputs:
                    b = Gtk.Button(label=d.description)
                    b.add_css_class("flat")
                    b.connect("clicked", lambda _b, i=st.index, n=d.name, p=pop: (
                        self._safe(m.move_stream, i, n), p.popdown(), self._invalidate()))
                    box.append(b)
                menu.set_popover(pop)
                row.add_suffix(menu)
            self.app_group.add(row)
            self.app_rows.append(row)

        default_in = next((d for d in inputs if d.is_default), None)
        if default_in:
            row = Adw.ActionRow(title=default_in.description, subtitle="Default microphone")
            row.add_suffix(self._mute_button(default_in.muted,
                                             lambda on: m.set_input_mute(default_in.name, on), mic=True))
            self.in_group.add(row)
            self.in_rows.append(row)
        mute_all = Adw.ActionRow(title="Mute every microphone")
        mute_all.add_suffix(icon_button("microphone-sensitivity-muted-symbolic", "Toggle", self._toggle_mic))
        self.in_group.add(mute_all)
        self.in_rows.append(mute_all)

    def _mute_button(self, muted: bool, on_toggle, mic: bool = False) -> Gtk.ToggleButton:
        on_icon, off_icon = (("microphone-sensitivity-muted-symbolic", "audio-input-microphone-symbolic")
                             if mic else ("audio-volume-muted-symbolic", "audio-volume-high-symbolic"))
        b = Gtk.ToggleButton(icon_name=on_icon if muted else off_icon,
                             active=muted, valign=Gtk.Align.CENTER, tooltip_text="Mute")
        b.add_css_class("flat")

        def toggled(btn):
            btn.set_icon_name(on_icon if btn.get_active() else off_icon)
            self._safe(on_toggle, btn.get_active())
        b.connect("toggled", toggled)
        return b

    def _choose_output(self, device) -> None:
        if not device.is_default:
            self._safe(self.ctx.mixer.set_default_output, device.name)
            for st in self.ctx.mixer.streams():
                self._safe(self.ctx.mixer.move_stream, st.index, device.name)
            self._invalidate()

    def _toggle_mic(self) -> None:
        try:
            muted = self.ctx.mixer.toggle_mic_mute()
            self.ctx.toast("Microphones muted" if muted else "Microphones live")
        except CommandError as exc:
            self.ctx.toast(str(exc))
        self._invalidate()

    def _invalidate(self) -> None:
        self._signature = None
        GLib.timeout_add(150, lambda: self.refresh() and False)
