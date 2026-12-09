# SPDX-License-Identifier: GPL-3.0-or-later
"""State shared by the window, its pages and the tray menu."""

from __future__ import annotations

from collections.abc import Callable

from traykit.core import modes, urlclean
from traykit.core.settings import Settings
from traykit.services import clipboard, keepawake, mixer, snippets


class Context:
    def __init__(self):
        self.settings = Settings()
        self.history = clipboard.History(limit=self.settings.get("clipboard.limit"),
                                         ignore_secrets=self.settings.get("clipboard.ignore_secrets"))
        self.snippets = snippets.Library()
        self.keepawake = keepawake.KeepAwake()
        self.mixer = mixer.Mixer(boost_limit=self.settings.get("mixer.boost_limit"))
        self.toast: Callable[[str], None] = print
        self.listeners: list[Callable[[str], None]] = []
        self.discord = None  # services.discord.Connector, set by the app
        self._mode_awake = False  # keep awake was started by the active mode
        self.presence = None  # services.presence.Presence, set by the app
        self.now_playing: dict | None = None  # the track the island last reported

    def set_mode(self, mode_id: str) -> dict | None:
        """Turn a mode on ("" turns the active one off). Returns the mode now on."""
        s = self.settings
        mode = modes.find(s, mode_id) if mode_id else None
        if mode_id and not mode:
            raise ValueError(f"no mode called {mode_id!r}")
        s.set("modes.active", mode["id"] if mode else "")
        if mode and mode["keep_awake"] and not self.keepawake.active:
            self.keepawake.start(s.get("keepawake.mode"))
            self._mode_awake = True
            self.notify("keepawake")
        elif self._mode_awake and not (mode and mode["keep_awake"]):
            self.keepawake.stop()
            self._mode_awake = False
            self.notify("keepawake")
        self.notify("modes")
        return mode

    def notify(self, what: str) -> None:
        """Tell the window and tray that `what` changed (clipboard, keepawake, features...)."""
        for listener in list(self.listeners):
            listener(what)

    def url_rules(self) -> urlclean.Rules:
        s = self.settings
        return urlclean.rules_from(s.get("urlcleaner.global"), s.get("urlcleaner.sites"),
                                   s.get("urlcleaner.disabled"))

    def copy(self, text: str, message: str | None = "Copied") -> None:
        if clipboard.write_text(text):
            if message:
                self.toast(message)
        else:
            self.toast("No clipboard tool found: install xclip or wl-clipboard")
