# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import time

from gi.repository import Adw, GLib, Gtk

from traykit.ui.pages.base import Page, clear, icon_button


def _ago(ts: float) -> str:
    delta = max(0, time.time() - ts)
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{int(delta // 60)} min ago"
    if delta < 86400:
        return f"{int(delta // 3600)} h ago"
    return time.strftime("%d %b", time.localtime(ts))


class ClipboardPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx, "Clipboard history")
        top = self.group()
        self.search = Gtk.SearchEntry(placeholder_text="Search the history")
        self.search.connect("search-changed", lambda *_: self.refresh())
        top.add(self.search)
        self.list_group = self.group("Recent copies", "Click a copy to put it back on the clipboard.")
        clear_btn = Gtk.Button(label="Clear", valign=Gtk.Align.CENTER)
        clear_btn.add_css_class("flat")
        clear_btn.connect("clicked", lambda *_: (ctx.history.clear(), self.refresh()))
        self.list_group.set_header_suffix(clear_btn)
        self.rows = []

        opts = self.group("Options")
        limit = Adw.SpinRow.new_with_range(5, 500, 5)
        limit.set_title("Copies to keep")
        limit.set_subtitle("Pinned copies don't count.")
        limit.set_value(ctx.settings.get("clipboard.limit"))
        limit.connect("notify::value", self._set_limit)
        opts.add(limit)
        secrets = Adw.SwitchRow(title="Skip things that look like secrets",
                                subtitle="Private keys and access tokens are never recorded.",
                                active=ctx.settings.get("clipboard.ignore_secrets"))
        secrets.connect("notify::active", self._set_secrets)
        opts.add(secrets)
        urls = Adw.SwitchRow(title="Clean copied links automatically",
                             subtitle="Removes tracking parameters as soon as a link is copied.",
                             active=ctx.settings.get("clipboard.clean_urls"))
        urls.connect("notify::active", lambda r, _p: ctx.settings.set("clipboard.clean_urls", r.get_active()))
        opts.add(urls)
        ctx.listeners.append(lambda what: what == "clipboard" and self.refresh())

    def _set_limit(self, row, _p):
        value = int(row.get_value())
        self.ctx.settings.set("clipboard.limit", value)
        self.ctx.history.limit = value

    def _set_secrets(self, row, _p):
        self.ctx.settings.set("clipboard.ignore_secrets", row.get_active())
        self.ctx.history.ignore_secrets = row.get_active()

    def refresh(self) -> None:
        clear(self.list_group, self.rows)
        matches = self.ctx.history.search(self.search.get_text())
        if not matches:
            row = Adw.ActionRow(title="Nothing copied yet" if not self.search.get_text() else "No match")
            self.list_group.add(row)
            self.rows.append(row)
        for index, entry in matches[:200]:
            preview = " ".join(entry.text.split())[:140]
            row = Adw.ActionRow(title=GLib.markup_escape_text(preview), activatable=True,
                                subtitle=_ago(entry.copied_at) + ("  ·  pinned" if entry.pinned else ""))
            row.set_title_lines(2)
            row.connect("activated", lambda _r, t=entry.text: self.ctx.copy(t))
            row.add_suffix(icon_button("view-pin-symbolic", "Unpin" if entry.pinned else "Pin",
                                       self._pin, index, not entry.pinned))
            row.add_suffix(icon_button("user-trash-symbolic", "Remove", self._remove, index))
            self.list_group.add(row)
            self.rows.append(row)

    def _pin(self, index, on):
        self.ctx.history.pin(index, on)
        self.refresh()

    def _remove(self, index):
        self.ctx.history.remove(index)
        self.refresh()
