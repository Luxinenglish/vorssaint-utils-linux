# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, GLib, Gtk

from traykit.core import urlclean
from traykit.services import clipboard
from traykit.ui.pages.base import Page, clear, icon_button


class UrlCleanerPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx, "URL cleaner")
        g = self.group("Clean a link", "Paste a link: tracking parameters are removed and the result copied.")
        self.entry = Adw.EntryRow(title="Link", show_apply_button=True)
        self.entry.connect("apply", self._clean_entry)
        g.add(self.entry)
        from_clip = Adw.ActionRow(title="Clean the link on the clipboard", activatable=True)
        from_clip.add_suffix(Gtk.Image(icon_name="edit-paste-symbolic"))
        from_clip.connect("activated", lambda *_: self._clean(clipboard.read_text() or ""))
        g.add(from_clip)
        self.result = Adw.ActionRow(title="", subtitle="")
        self.result.set_visible(False)
        g.add(self.result)

        rules = self.group("Your rules", "Extra parameter names to remove. Use “site|name” for one site only.")
        self.add_row = Adw.EntryRow(title="Add a parameter, e.g. ref or example.com|tag",
                                    show_apply_button=True)
        self.add_row.connect("apply", self._add_rule)
        rules.add(self.add_row)
        self.rules_group = rules
        self.rule_rows = []

    def _clean_entry(self, row):
        self._clean(row.get_text())

    def _clean(self, text: str):
        result = urlclean.clean(text, self.ctx.url_rules())
        self.result.set_visible(True)
        if result is None:
            self.result.set_title("That is not a web link")
            self.result.set_subtitle("")
            return
        self.result.set_title(GLib.markup_escape_text(result.url))
        if result.removed:
            self.result.set_subtitle("Removed " + ", ".join(result.removed) + " · copied")
            self.ctx.copy(result.url, None)
        else:
            self.result.set_subtitle("Nothing to remove")

    def _add_rule(self, row):
        text = row.get_text().strip()
        site, sep, name = text.partition("|")
        s = self.ctx.settings
        if sep:
            key, param = urlclean.site_key(site), urlclean.parameter_name(name)
            if not key or not param:
                self.ctx.toast("Write it as site|name, e.g. example.com|tag")
                return
            tokens = urlclean.tokens(s.get("urlcleaner.sites"))
            tokens.setdefault(key, set()).add(param)
            s.set("urlcleaner.sites", urlclean.storage_value(tokens))
        else:
            param = urlclean.parameter_name(text)
            if not param:
                self.ctx.toast("A parameter name has no spaces, commas or = signs")
                return
            names = {n.strip() for n in (s.get("urlcleaner.global") or "").split(",") if n.strip()}
            names.add(param)
            s.set("urlcleaner.global", ", ".join(sorted(names)))
        row.set_text("")
        self.refresh()

    def _remove_rule(self, site: str, name: str):
        s = self.ctx.settings
        if site == urlclean.ALL_SITES:
            names = {n.strip() for n in (s.get("urlcleaner.global") or "").split(",") if n.strip()} - {name}
            s.set("urlcleaner.global", ", ".join(sorted(names)))
        else:
            tokens = urlclean.tokens(s.get("urlcleaner.sites"))
            tokens.get(site, set()).discard(name)
            s.set("urlcleaner.sites", urlclean.storage_value({k: v for k, v in tokens.items() if v}))
        self.refresh()

    def refresh(self) -> None:
        clear(self.rules_group, self.rule_rows)
        rules = self.ctx.url_rules()
        for site in sorted(rules.added):
            for name in sorted(rules.added[site]):
                row = Adw.ActionRow(title=GLib.markup_escape_text(name),
                                    subtitle=GLib.markup_escape_text(site or "Every site"))
                row.add_suffix(icon_button("user-trash-symbolic", "Remove", self._remove_rule, site, name))
                self.rules_group.add(row)
                self.rule_rows.append(row)
