# SPDX-License-Identifier: GPL-3.0-or-later
"""One page per feature. `PAGES` maps a feature key to its page class."""

from __future__ import annotations

from traykit.ui.pages.cleaner import CleanerPage
from traykit.ui.pages.clipboard import ClipboardPage
from traykit.ui.pages.discord import DiscordPage
from traykit.ui.pages.features import FeaturesPage
from traykit.ui.pages.keepawake import KeepAwakePage
from traykit.ui.pages.mixer import MixerPage
from traykit.ui.pages.modes import ModesPage
from traykit.ui.pages.monitor import MonitorPage
from traykit.ui.pages.ports import PortsPage
from traykit.ui.pages.presence import PresencePage
from traykit.ui.pages.processes import ProcessesPage
from traykit.ui.pages.snippets import SnippetsPage
from traykit.ui.pages.urlcleaner import UrlCleanerPage

PAGES = {
    "mixer": MixerPage,
    "monitor": MonitorPage,
    "clipboard": ClipboardPage,
    "snippets": SnippetsPage,
    "keepawake": KeepAwakePage,
    "ports": PortsPage,
    "processes": ProcessesPage,
    "cleaner": CleanerPage,
    "urlcleaner": UrlCleanerPage,
    "discord": DiscordPage,
    "modes": ModesPage,
    "presence": PresencePage,
}

__all__ = ["PAGES", "FeaturesPage"]
