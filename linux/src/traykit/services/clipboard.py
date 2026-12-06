# SPDX-License-Identifier: GPL-3.0-or-later
"""Clipboard history: the store, and watchers for Wayland and X11.

Only text is kept. Entries live in the user's data directory with 0600
permissions and can be pinned so they survive the size limit.
"""

from __future__ import annotations

import re
import subprocess
import threading
import time
from dataclasses import asdict, dataclass

from traykit.core import paths, storage
from traykit.services import runner

MAX_ENTRY_CHARS = 100_000

# Things that look like secrets are not recorded when `ignore_secrets` is on.
_SECRET_PATTERNS = [
    re.compile(r"^-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"^(ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}$"),
    re.compile(r"^sk-[A-Za-z0-9_-]{20,}$"),
    re.compile(r"^xox[abprs]-[A-Za-z0-9-]{10,}$"),
    re.compile(r"^AKIA[0-9A-Z]{16}$"),
]


def looks_secret(text: str) -> bool:
    stripped = text.strip()
    return any(p.search(stripped) for p in _SECRET_PATTERNS)


@dataclass
class Entry:
    text: str
    copied_at: float
    pinned: bool = False


class History:
    def __init__(self, path=None, limit: int = 50, ignore_secrets: bool = True, clock=time.time):
        self.path = path or paths.data_dir() / "clipboard.json"
        self.limit = limit
        self.ignore_secrets = ignore_secrets
        self.clock = clock
        raw = storage.read_json(self.path, [])
        self.entries: list[Entry] = []
        for item in raw if isinstance(raw, list) else []:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                self.entries.append(Entry(item["text"], float(item.get("copied_at", 0)),
                                          bool(item.get("pinned", False))))

    def save(self) -> None:
        storage.write_json(self.path, [asdict(e) for e in self.entries])

    def add(self, text: str) -> bool:
        """Record a copy. Returns False when it was ignored."""
        if not text or not text.strip() or len(text) > MAX_ENTRY_CHARS:
            return False
        if self.ignore_secrets and looks_secret(text):
            return False
        if self.entries and self.entries[0].text == text:
            return False
        pinned = any(e.pinned for e in self.entries if e.text == text)
        self.entries = [e for e in self.entries if e.text != text]
        self.entries.insert(0, Entry(text, self.clock(), pinned))
        self._trim()
        self.save()
        return True

    def _trim(self) -> None:
        unpinned = [e for e in self.entries if not e.pinned]
        drop = {id(e) for e in unpinned[self.limit:]}
        self.entries = [e for e in self.entries if id(e) not in drop]

    def pin(self, index: int, on: bool = True) -> None:
        self.entries[index].pinned = on
        self.save()

    def remove(self, index: int) -> None:
        del self.entries[index]
        self.save()

    def clear(self, keep_pinned: bool = True) -> None:
        self.entries = [e for e in self.entries if keep_pinned and e.pinned]
        self.save()

    def search(self, query: str) -> list[tuple[int, Entry]]:
        q = query.casefold()
        return [(i, e) for i, e in enumerate(self.entries) if q in e.text.casefold()]


# Reading and writing the system clipboard ------------------------------
def backend() -> str | None:
    """Prefer xclip, which also works through XWayland, over wl-clipboard.

    On GNOME, wl-paste has to take focus with a hidden window to read, which
    flickers once per poll; XWayland's clipboard is kept in sync by the
    compositor and can be read silently.
    """
    import os
    if os.environ.get("DISPLAY") and runner.available("xclip"):
        return "x11"
    if os.environ.get("WAYLAND_DISPLAY") and runner.available("wl-copy"):
        return "wayland"
    return None


def read_text(run=runner.run) -> str | None:
    kind = backend()
    try:
        if kind == "wayland":
            return run(["wl-paste", "--no-newline", "--type", "text/plain"], timeout=2)
        if kind == "x11":
            return run(["xclip", "-o", "-selection", "clipboard"], timeout=2)
    except runner.CommandError:
        return None
    return None


def write_text(text: str) -> bool:
    kind = backend()
    if kind == "wayland":
        args = ["wl-copy", "--type", "text/plain"]
    elif kind == "x11":
        args = ["xclip", "-selection", "clipboard", "-in"]
    else:
        return False
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, text=True)
    proc.communicate(text, timeout=2)
    return proc.returncode == 0


class PollingWatcher:
    """Polls the clipboard once a second and reports new text on a thread.

    Polling works everywhere a command-line clipboard tool works, including
    GNOME on Wayland where clipboard-change notifications are not given to
    background programs.
    """

    def __init__(self, on_text, interval: float = 1.0, read=read_text):
        self.on_text, self.interval, self.read = on_text, interval, read
        self._stop = threading.Event()
        self._last: str | None = None
        self._thread: threading.Thread | None = None

    def poll_once(self) -> None:
        text = self.read()
        if text is not None and text != self._last:
            first = self._last is None
            self._last = text
            if not first:
                self.on_text(text)

    def start(self) -> None:
        if self._thread:
            return
        self._thread = threading.Thread(target=self._loop, name="clipboard-watch", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.poll_once()
            except Exception:  # noqa: BLE001 - a bad read must not kill the watcher
                pass

    def stop(self) -> None:
        self._stop.set()
