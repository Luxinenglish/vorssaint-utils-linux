# SPDX-License-Identifier: GPL-3.0-or-later
"""Discord filter: pick people and servers by id; their messages go to the island."""

from __future__ import annotations

from gi.repository import Adw, Gtk

from traykit.services import discord
from traykit.ui.pages.base import Page, clear, icon_button

HELP = ("Create an application at discord.com/developers/applications, add a redirect "
        "(for example http://localhost/) under OAuth2, and paste its Client ID here. Discord asks "
        "you once to approve it. Turn on Developer Mode in Discord's Advanced settings, then "
        "right-click a person or a server and choose Copy ID.")


class DiscordPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx, "Discord filter")
        s = ctx.settings
        g = self.group("Connection", HELP)
        self.client = Adw.EntryRow(title="Client ID", show_apply_button=True)
        self.client.set_text(str(s.get("discord.client_id") or ""))
        self.client.connect("apply", self._set_client)
        g.add(self.client)
        self.redirect = Adw.EntryRow(title="Redirect URI (as in the portal)", show_apply_button=True)
        self.redirect.set_text(str(s.get("discord.redirect_uri") or ""))
        self.redirect.connect("apply", self._set_redirect)
        g.add(self.redirect)
        self.status = Adw.ActionRow(title="Status")
        self.reconnect = Gtk.Button(label="Reconnect", valign=Gtk.Align.CENTER)
        self.reconnect.connect("clicked", self._reconnect)
        self.status.add_suffix(self.reconnect)
        g.add(self.status)
        self.others = Adw.SwitchRow(title="Show other Discord notifications",
                                    subtitle="Off: only the people and servers below reach the island")
        self.others.set_active(bool(s.get("discord.show_others")))
        self.others.connect("notify::active", self._set_others)
        g.add(self.others)
        self.sound = Adw.SwitchRow(title="Play a sound",
                                   subtitle="For the messages shown here; turn off Discord's own sounds")
        self.sound.set_active(bool(s.get("discord.sound")))
        self.sound.connect("notify::active", lambda row, _p: self.ctx.settings.set("discord.sound",
                                                                                  row.get_active()))
        g.add(self.sound)

        self.lists = {}
        for key, title, hint in (("users", "People", "User ID"), ("guilds", "Servers", "Server ID")):
            group = self.group(title)
            entry = Adw.EntryRow(title=f"Add a {hint}", show_apply_button=True)
            entry.connect("apply", self._add, key)
            group.add(entry)
            self.lists[key] = (group, [])
        ctx.listeners.append(lambda what: what == "discord" and self.refresh())
        self.refresh()

    def _changed(self) -> None:
        self.ctx.notify("discord-settings")
        self.refresh()

    def _set_client(self, row):
        value = row.get_text().strip()
        if value and not discord.valid_id(value):
            self.ctx.toast("A client ID is a long number")
            return
        if value != self.ctx.settings.get("discord.client_id"):
            discord.forget_token()
        self.ctx.settings.set("discord.client_id", value)
        self._changed()

    def _set_redirect(self, row):
        self.ctx.settings.set("discord.redirect_uri", row.get_text().strip())
        self._changed()

    def _set_others(self, row, _p):
        self.ctx.settings.set("discord.show_others", row.get_active())
        self.ctx.notify("discord")

    def _reconnect(self, *_):
        if self.ctx.discord:
            self.ctx.discord.stop()
        self._changed()

    def _add(self, row, key):
        value = row.get_text().strip()
        if not discord.valid_id(value):
            self.ctx.toast("An ID is a long number: right-click, Copy ID")
            return
        ids = list(self.ctx.settings.get(f"discord.{key}") or [])
        if value not in ids:
            ids.append(value)
            self.ctx.settings.set(f"discord.{key}", ids)
        row.set_text("")
        self.refresh()

    def _remove(self, key, value):
        ids = [i for i in self.ctx.settings.get(f"discord.{key}") or [] if i != value]
        self.ctx.settings.set(f"discord.{key}", ids)
        self.refresh()

    def refresh(self) -> None:
        d = self.ctx.discord
        state = d.state if d else "off"
        if not self.ctx.settings.get("discord.client_id"):
            state = "set the Client ID first"
        self.status.set_subtitle(state)
        for key, (group, rows) in self.lists.items():
            clear(group, rows)
            for value in self.ctx.settings.get(f"discord.{key}") or []:
                row = Adw.ActionRow(title=value)
                row.add_suffix(icon_button("user-trash-symbolic", "Remove", self._remove, key, value))
                group.add(row)
                rows.append(row)
