# SPDX-License-Identifier: GPL-3.0-or-later
"""Discord music status: the track you play, as "Listening to" on your Discord profile."""

from __future__ import annotations

from gi.repository import Adw

from traykit.services import discord
from traykit.ui.pages.base import Page

HELP = ("Traykit shows the music the island sees (title, artist, cover and time) as \"Listening to\" "
        "on Discord, through the Discord app on this computer. It uses the application from the Discord "
        "filter: Discord shows its name, so you may call it Deezer in the developer portal. Pausing clears it.")


class PresencePage(Page):
    def __init__(self, ctx):
        super().__init__(ctx, "Discord music status")
        s = ctx.settings
        g = self.group("Music status", HELP)
        self.client = Adw.EntryRow(title="Discord application (Client ID)", show_apply_button=True)
        self.client.set_text(str(s.get("discord.client_id") or ""))
        self.client.connect("apply", self._set_client)
        g.add(self.client)
        self.players = Adw.EntryRow(title="Players (empty: any)", show_apply_button=True,
                                    tooltip_text="Player names, comma separated: deezer, spotify…")
        self.players.set_text(", ".join(s.get("presence.players") or []))
        self.players.connect("apply", self._set_players)
        g.add(self.players)
        self.track = Adw.ActionRow(title="Now")
        g.add(self.track)
        ctx.listeners.append(lambda what: what in ("presence", "discord-settings", "now-playing") and self.refresh())
        self.refresh()

    def _set_client(self, row):
        value = row.get_text().strip()
        if value and not discord.valid_id(value):
            self.ctx.toast("A client ID is a long number")
            return
        if value != self.ctx.settings.get("discord.client_id"):
            discord.forget_token()
        self.ctx.settings.set("discord.client_id", value)
        self.ctx.notify("discord-settings")

    def _set_players(self, row):
        players = [p.strip() for p in row.get_text().split(",") if p.strip()]
        self.ctx.settings.set("presence.players", players)
        self.ctx.notify("presence")

    def refresh(self) -> None:
        t = self.ctx.now_playing
        if not self.ctx.settings.get("discord.client_id"):
            self.track.set_subtitle("Set the Client ID first")
        elif not t:
            self.track.set_subtitle("Nothing playing (the GNOME island reports the music)")
        else:
            state = "playing" if t.get("playing") else "paused"
            self.track.set_subtitle(f"{t.get('title')} — {t.get('artist') or '?'} ({t.get('player')}, {state})")
