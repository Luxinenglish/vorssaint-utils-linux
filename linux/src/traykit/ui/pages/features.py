# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from pathlib import Path

from gi.repository import Adw, Gio, Gtk

from traykit.core import features
from traykit.services import runner
from traykit.ui.pages.base import Page


class FeaturesPage(Page):
    """Install only what you use: uninstalled features stop running and leave the sidebar."""

    def __init__(self, ctx):
        super().__init__(ctx, "Features")
        presets = self.group("Presets", "Start from a set, then adjust below.")
        for name in features.PRESETS:
            row = Adw.ActionRow(title=name.capitalize(), activatable=True,
                                subtitle=", ".join(features.BY_KEY[k].title for k in features.PRESETS[name]))
            row.connect("activated", lambda _r, n=name: self._preset(n))
            presets.add(row)
        g = self.group("Features")
        self.switches = {}
        for f in features.CATALOG:
            missing = [r for r in f.requires if not runner.available(r)]
            row = Adw.SwitchRow(title=f.title, subtitle=f.summary + (
                f"  ·  needs {', '.join(missing)}" if missing else ""), active=ctx.settings.is_installed(f.key))
            row.add_prefix(Gtk.Image(icon_name=f.icon))
            row.connect("notify::active", lambda r, _p, k=f.key: self._toggle(k, r.get_active()))
            g.add(row)
            self.switches[f.key] = row

        backup = self.group("Settings file", "Move your settings to another computer or keep them in dotfiles.")
        exp = Adw.ActionRow(title="Export settings…", activatable=True)
        exp.connect("activated", lambda *_: self._export())
        imp = Adw.ActionRow(title="Import settings…", activatable=True)
        imp.connect("activated", lambda *_: self._import())
        backup.add(exp)
        backup.add(imp)
        self._syncing = False

    def _toggle(self, key: str, on: bool) -> None:
        if self._syncing:
            return
        self.ctx.settings.install(key, on)
        self.ctx.notify("features")

    def _preset(self, name: str) -> None:
        self.ctx.settings.apply_preset(name)
        self.refresh()
        self.ctx.notify("features")

    def refresh(self) -> None:
        self._syncing = True
        for key, row in self.switches.items():
            row.set_active(self.ctx.settings.is_installed(key))
        self._syncing = False

    def _dialog(self) -> Gtk.FileDialog:
        d = Gtk.FileDialog(initial_name="traykit-settings.json")
        filt = Gtk.FileFilter(name="JSON")
        filt.add_pattern("*.json")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        d.set_filters(store)
        return d

    def _export(self) -> None:
        def done(dialog, result):
            try:
                f = dialog.save_finish(result)
            except Exception:  # noqa: BLE001 - cancelled
                return
            self.ctx.settings.export_to(Path(f.get_path()))
            self.ctx.toast("Settings exported")
        self._dialog().save(self.get_root(), None, done)

    def _import(self) -> None:
        def done(dialog, result):
            try:
                f = dialog.open_finish(result)
            except Exception:  # noqa: BLE001 - cancelled
                return
            try:
                self.ctx.settings.import_from(Path(f.get_path()))
            except (OSError, ValueError) as exc:
                self.ctx.toast(f"Could not import: {exc}")
                return
            self.refresh()
            self.ctx.notify("features")
            self.ctx.toast("Settings imported")
        self._dialog().open(self.get_root(), None, done)
