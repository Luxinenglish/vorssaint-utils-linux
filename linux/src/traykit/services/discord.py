# SPDX-License-Identifier: GPL-3.0-or-later
"""Discord messages from chosen people and servers, through Discord's local RPC.

Discord's desktop app listens on a local socket (discord-ipc-N). With your own
application from the Discord Developer Portal, Traykit asks once for the `rpc`
and `rpc.notifications.read` scopes (Discord shows an approval window), keeps
the token, and receives NOTIFICATION_CREATE for each message Discord would
notify. Each one carries the author's id and the channel's id; the channel's
server comes from GET_CHANNEL. Messages from the people and servers in your
lists go to the island.

Network: only discord.com, to exchange and refresh the token (PKCE, no client
secret), and Discord's CDN for avatars. Messages arrive over the local socket.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import select
import socket
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from traykit.core import paths, storage

TOKEN_URL = "https://discord.com/api/oauth2/token"
SCOPES = ["rpc", "rpc.notifications.read"]
AVATAR_HOSTS = ("cdn.discordapp.com", "media.discordapp.net", "discord.com")
_ID = re.compile(r"^\d{15,22}$")


class DiscordError(RuntimeError):
    pass


@dataclass
class Message:
    author_id: str
    author: str
    channel_id: str
    guild_id: str | None
    title: str
    body: str
    icon_url: str

    @property
    def uri(self) -> str:
        """Opens the conversation in the Discord app."""
        return f"discord://-/channels/{self.guild_id or '@me'}/{self.channel_id}"


def valid_id(value: str) -> bool:
    return bool(_ID.match(value.strip()))


def matches(message: Message, users, guilds) -> bool:
    """A message passes when its author or its server is in the lists."""
    return message.author_id in set(users) or (message.guild_id is not None and message.guild_id in set(guilds))


def parse_notification(data: dict, guild_id: str | None) -> Message:
    msg = data.get("message") or {}
    author = msg.get("author") or {}
    return Message(
        author_id=str(author.get("id", "")),
        author=author.get("global_name") or author.get("username") or "",
        channel_id=str(data.get("channel_id") or msg.get("channel_id") or ""),
        guild_id=guild_id,
        title=data.get("title") or "",
        body=data.get("body") or msg.get("content") or "",
        icon_url=data.get("icon_url") or "",
    )


def token_path() -> Path:
    return paths.data_dir() / "discord-token.json"


def ipc_path() -> str | None:
    run = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    for base in (run, f"{run}/app/com.discordapp.Discord", f"{run}/snap.discord", "/tmp"):
        for i in range(10):
            p = f"{base}/discord-ipc-{i}"
            if os.path.exists(p):
                return p
    return None


def _post_form(form: dict) -> dict:
    req = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(form).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded",
                                          "User-Agent": "Traykit"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise DiscordError(f"Discord refused the token ({exc.code})") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise DiscordError(f"cannot reach discord.com: {exc}") from exc


def _store_token(token: dict) -> dict:
    token = dict(token)
    token["expires_at"] = time.time() + float(token.get("expires_in", 0)) - 60
    storage.write_json(token_path(), token)
    return token


def forget_token() -> None:
    try:
        token_path().unlink()
    except FileNotFoundError:
        pass


def avatar_file(url: str) -> str:
    """Download a notification icon into the cache; '' when it cannot."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in AVATAR_HOSTS:
        return ""
    folder = paths.ensure(paths.cache_dir() / "discord-avatars")
    target = folder / (hashlib.sha1(url.encode()).hexdigest() + ".png")
    if target.exists():
        return str(target)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Traykit"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = resp.read(2_000_000)
    except (urllib.error.URLError, TimeoutError, ValueError):
        return ""
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    return str(target)


class Ipc:
    """Discord's local RPC: frames of [opcode u32][length u32][JSON]."""

    def __init__(self, path: str, client_id: str):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        self.sock.connect(path)
        self.events: deque[dict] = deque()
        self._send(0, {"v": 1, "client_id": client_id})
        _op, ready = self._recv()
        if ready.get("evt") != "READY":
            raise DiscordError(f"Discord did not accept the connection: {ready}")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _send(self, op: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.sock.sendall(struct.pack("<II", op, len(data)) + data)

    def _read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("Discord closed the connection")
            buf += chunk
        return buf

    def _recv(self) -> tuple[int, dict]:
        op, length = struct.unpack("<II", self._read(8))
        payload = json.loads(self._read(length))
        if op == 2:  # close
            raise ConnectionError(f"Discord closed the connection: {payload.get('message', '')}")
        return op, payload

    def command(self, cmd: str, args: dict | None = None, evt: str | None = None, timeout: float = 10) -> dict:
        nonce = str(uuid.uuid4())
        msg = {"cmd": cmd, "args": args or {}, "nonce": nonce}
        if evt:
            msg["evt"] = evt
        self._send(1, msg)
        self.sock.settimeout(timeout)
        try:
            while True:
                _op, reply = self._recv()
                if reply.get("nonce") == nonce:
                    if reply.get("evt") == "ERROR":
                        data = reply.get("data") or {}
                        raise DiscordError(f"{cmd}: {data.get('message', data)}")
                    return reply.get("data") or {}
                self.events.append(reply)  # an event that arrived meanwhile
        finally:
            self.sock.settimeout(None)

    def next_event(self, timeout: float) -> dict | None:
        if self.events:
            return self.events.popleft()
        # Wait for the first byte only: a timeout inside a frame would lose it.
        ready, _w, _x = select.select([self.sock], [], [], timeout)
        if not ready:
            return None
        self.sock.settimeout(30)
        try:
            return self._recv()[1]
        finally:
            self.sock.settimeout(None)


class Connector:
    """Runs in a thread: connects, authorizes once, then forwards matching messages."""

    RETRY_SECONDS = 20

    def __init__(self, settings, on_message: Callable[[Message, str], None],
                 on_state: Callable[[str], None] = lambda s: None):
        self.settings = settings
        self.on_message = on_message
        self.on_state = on_state
        self.state = "off"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._ipc: Ipc | None = None
        self._guilds: dict[str, str | None] = {}

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def connected(self) -> bool:
        return self.state == "connected"

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="traykit-discord", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._ipc:
            self._ipc.close()
        self._set_state("off")

    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.on_state(state)

    # Token -------------------------------------------------------------
    def _client_id(self) -> str:
        client_id = str(self.settings.get("discord.client_id") or "").strip()
        if not valid_id(client_id):
            raise DiscordError("set your Discord application's client ID first")
        return client_id

    def _token(self, ipc: Ipc, client_id: str) -> dict:
        token = storage.read_json(token_path(), {})
        if token.get("client_id") == client_id and token.get("access_token"):
            if token.get("expires_at", 0) > time.time():
                return token
            if token.get("refresh_token"):
                try:
                    fresh = _post_form({"grant_type": "refresh_token", "refresh_token": token["refresh_token"],
                                        "client_id": client_id})
                    return _store_token({**fresh, "client_id": client_id})
                except DiscordError:
                    pass  # ask again below
        self._set_state("waiting for approval in Discord")
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        code = ipc.command("AUTHORIZE", {"client_id": client_id, "scopes": SCOPES,
                                         "code_challenge": challenge, "code_challenge_method": "S256"},
                           timeout=300)["code"]
        form = {"grant_type": "authorization_code", "code": code, "client_id": client_id,
                "code_verifier": verifier}
        redirect = str(self.settings.get("discord.redirect_uri") or "").strip()
        if redirect:
            form["redirect_uri"] = redirect
        return _store_token({**_post_form(form), "client_id": client_id})

    # Loop --------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._session()
            except (DiscordError, OSError, ConnectionError, ValueError, KeyError) as exc:
                if self._stop.is_set():
                    break
                self._set_state(f"error: {exc}")
            finally:
                if self._ipc:
                    self._ipc.close()
                    self._ipc = None
            self._stop.wait(self.RETRY_SECONDS)

    def _session(self) -> None:
        client_id = self._client_id()
        path = ipc_path()
        if not path:
            self._set_state("waiting for Discord to start")
            return
        self._set_state("connecting")
        ipc = self._ipc = Ipc(path, client_id)
        token = self._token(ipc, client_id)
        try:
            ipc.command("AUTHENTICATE", {"access_token": token["access_token"]})
        except DiscordError:
            forget_token()  # revoked or broken: ask again next time
            raise
        ipc.command("SUBSCRIBE", evt="NOTIFICATION_CREATE")
        self._set_state("connected")
        while not self._stop.is_set():
            event = ipc.next_event(timeout=1.0)
            if event and event.get("evt") == "NOTIFICATION_CREATE":
                self._handle(ipc, event.get("data") or {})

    def _guild_of(self, ipc: Ipc, channel_id: str) -> str | None:
        if channel_id not in self._guilds:
            try:
                self._guilds[channel_id] = ipc.command("GET_CHANNEL", {"channel_id": channel_id}).get("guild_id")
            except DiscordError:
                return None
        return self._guilds[channel_id]

    def _handle(self, ipc: Ipc, data: dict) -> None:
        channel_id = str(data.get("channel_id") or "")
        message = parse_notification(data, self._guild_of(ipc, channel_id) if channel_id else None)
        if not matches(message, self.settings.get("discord.users") or [], self.settings.get("discord.guilds") or []):
            return
        self.on_message(message, avatar_file(message.icon_url) if message.icon_url else "")
