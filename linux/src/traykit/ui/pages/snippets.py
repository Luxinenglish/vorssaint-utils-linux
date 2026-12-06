# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from gi.repository import Adw, GLib, Gtk

from traykit.services import clipboard, snippets
from traykit.ui.pages.base import Page, clear, icon_button


class SnippetsPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx, "Text snippets")
        add = self.group("New snippet", "Placeholders: {date}, {time}, {datetime}, {clipboard}.")
        self.title_row = Adw.EntryRow(title="Title")
        add.add(self.title_row)
        self.text_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=8, bottom_margin=8,
                                      left_margin=12, right_margin=12)
        self.text_view.set_size_request(-1, 90)
        frame = Adw.PreferencesRow(child=self.text_view, activatable=False)
        add.add(frame)
        save = Gtk.Button(label="Save snippet", halign=Gtk.Align.END, margin_top=6, css_classes=["suggested-action"])
        save.connect("clicked", self._save)
        add.add(save)
        self.list_group = self.group("Saved", "Click a snippet to copy it.")
        self.rows = []

    def _save(self, *_):
        buf = self.text_view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        if not text.strip():
            self.ctx.toast("Write some text first")
            return
        self.ctx.snippets.add(self.title_row.get_text(), text)
        self.title_row.set_text("")
        buf.set_text("")
        self.refresh()

    def refresh(self) -> None:
        clear(self.list_group, self.rows)
        if not self.ctx.snippets.items:
            row = Adw.ActionRow(title="No snippets yet")
            self.list_group.add(row)
            self.rows.append(row)
        for s in self.ctx.snippets.items:
            row = Adw.ActionRow(title=GLib.markup_escape_text(s.title), activatable=True,
                                subtitle=GLib.markup_escape_text(" ".join(s.text.split())[:120]))
            row.connect("activated", lambda _r, sn=s: self._copy(sn))
            row.add_suffix(icon_button("user-trash-symbolic", "Delete", self._remove, s.id))
            self.list_group.add(row)
            self.rows.append(row)

    def _copy(self, snippet):
        current = (clipboard.read_text() or "") if "{clipboard}" in snippet.text else ""
        self.ctx.copy(snippets.expand(snippet.text, clipboard=current), f"“{snippet.title}” copied")

    def _remove(self, snippet_id):
        self.ctx.snippets.remove(snippet_id)
        self.refresh()
