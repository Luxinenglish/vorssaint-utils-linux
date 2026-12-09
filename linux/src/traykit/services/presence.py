# SPDX-License-Identifier: GPL-3.0-or-later
"""Discord Rich Presence for the music you play: "Listening to" with the track, the cover and the time.

The GNOME island reads the players (MPRIS) and hands the current track to Traykit
over D-Bus: sandboxed players such as Deezer's snap only answer GNOME Shell. Traykit
passes it to the Discord app on this computer through its local RPC socket, with the
application you set up for the Discord filter. Nothing goes to the network from here.
"""

from __future__ import annotations

import os
import queue
import threading
import time

from traykit.services import discord

RETRY_SECONDS = 15


def _text(value, limit: int = 128) -> str:
    text = " ".join(str(value or "").split())[:limit]
    return text if len(text) != 1 else text + " "  # Discord wants at least 2 characters


def wanted(track: dict, players: list[str]) -> bool:
    """Whether this player's music is shown: any player when the list is empty."""
    if not players:
        return True
    name = str(track.get("player") or "").lower()
    return any(p.strip().lower() in name for p in players if p.strip())


def activity(track: dict | None, now: float | None = None) -> dict | None:
    """The Discord activity for a track, or None to clear it (nothing playing, or paused)."""
    if not track or not track.get("playing"):
        return None
    title = _text(track.get("title"))
    if not title:
        return None
    # "Listening to <title>": the activity takes the track's name instead of the Discord application's.
    act: dict = {"type": 2, "name": title, "status_display_type": 0, "details": title}
    artist = _text(track.get("artist"))
    if artist:
        act["state"] = artist
    now_ms = int((time.time() if now is None else now) * 1000)
    position = max(0, int(track.get("position") or 0)) // 1000  # microseconds to ms
    length = max(0, int(track.get("length") or 0)) // 1000
    if length:
        start = now_ms - min(position, length)
        act["timestamps"] = {"start": start, "end": start + length}
    art = str(track.get("art") or "")
    if art.startswith(("https://", "http://")) and len(art) <= 512:
        act["assets"] = {"large_image": art}
        album = _text(track.get("album"))
        if album:
            act["assets"]["large_text"] = album
    url = str(track.get("url") or "")
    if url.startswith("https://") and len(url) <= 512:
        label = "Listen on Deezer" if "deezer.com" in url else "Listen"
        act["buttons"] = [{"label": label, "url": url}]
    return act


class Presence:
    """Keeps Discord's activity in step with the track, on a thread of its own."""

    def __init__(self, client_id: str, players: list[str]):
        self.client_id = client_id
        self.players = players
        self._queue: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="traykit-presence", daemon=True)
        self._thread.start()

    def update(self, track: dict | None) -> None:
        self._queue.put(track if track and wanted(track, self.players) else None)

    def stop(self) -> None:
        self._stop.set()
        self._queue.put(None)
        self._thread.join(timeout=3)

    def _run(self) -> None:
        ipc = None
        latest: dict | None = None
        sent: dict | None = None
        dirty = False
        while not self._stop.is_set():
            try:
                latest = self._queue.get(timeout=RETRY_SECONDS if dirty else None)
                while True:  # only the newest track counts
                    latest = self._queue.get_nowait()
            except queue.Empty:
                pass
            if self._stop.is_set():
                break
            act = activity(latest)
            if act == sent and not dirty:
                continue
            try:
                if ipc is None:
                    path = discord.ipc_path()
                    if not path:
                        raise ConnectionError("Discord is not running")
                    ipc = discord.Ipc(path, self.client_id)
                ipc.command("SET_ACTIVITY", {"pid": os.getpid(), **({"activity": act} if act else {})})
                sent, dirty = act, False
            except (OSError, ConnectionError, ValueError, discord.DiscordError):
                if ipc:
                    ipc.close()
                ipc = None
                dirty = act is not None  # try again later only when there is something to show
                sent = None
        if ipc:
            try:
                ipc.command("SET_ACTIVITY", {"pid": os.getpid()}, timeout=2)
            except (OSError, ConnectionError, ValueError, discord.DiscordError):
                pass
            ipc.close()
