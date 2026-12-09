# SPDX-License-Identifier: GPL-3.0-or-later
import json
import struct

from traykit.services import discord


def note(author="279205522970902528", channel="1307292146751111179"):
    return {"channel_id": channel, "title": "Dr.TableBasse", "body": "salut", "icon_url": "",
            "message": {"id": "1", "content": "salut", "author": {"id": author, "username": "dr"}}}


def test_parse_and_match():
    dm = discord.parse_notification(note(), None)
    assert dm.author_id == "279205522970902528" and dm.guild_id is None
    assert dm.uri == "discord://-/channels/@me/1307292146751111179"
    assert discord.matches(dm, ["279205522970902528"], [])
    assert not discord.matches(dm, ["1072121997942861824"], ["199737254929760256"])
    in_server = discord.parse_notification(note(author="42"), "199737254929760256")
    assert discord.matches(in_server, [], ["199737254929760256"])
    assert in_server.uri == "discord://-/channels/199737254929760256/1307292146751111179"


def test_valid_id():
    assert discord.valid_id("279205522970902528")
    assert not discord.valid_id("abc") and not discord.valid_id("12") and not discord.valid_id("")


def test_avatar_refuses_other_hosts():
    assert discord.avatar_file("http://cdn.discordapp.com/a.png") == ""
    assert discord.avatar_file("https://example.com/a.png") == ""


class FakeSock:
    """Replays Discord frames; records what Traykit sends."""

    def __init__(self, frames):
        self.data = b"".join(struct.pack("<II", op, len(json.dumps(p).encode())) + json.dumps(p).encode()
                             for op, p in frames)
        self.sent = []

    def recv(self, n):
        chunk, self.data = self.data[:n], self.data[n:]
        return chunk

    def sendall(self, b):
        self.sent.append(b)

    def settimeout(self, _t):
        pass


def test_command_keeps_events_that_arrive_meanwhile(monkeypatch):
    ipc = discord.Ipc.__new__(discord.Ipc)
    from collections import deque
    ipc.events = deque()
    nonce = "n1"
    monkeypatch.setattr(discord.uuid, "uuid4", lambda: nonce)
    ipc.sock = FakeSock([(1, {"evt": "NOTIFICATION_CREATE", "data": note()}),
                         (1, {"cmd": "GET_CHANNEL", "nonce": nonce, "data": {"guild_id": "9" * 18}})])
    assert ipc.command("GET_CHANNEL", {"channel_id": "1"})["guild_id"] == "9" * 18
    assert ipc.events.popleft()["evt"] == "NOTIFICATION_CREATE"


def test_connector_forwards_only_matches(tmp_path):
    from traykit.core.settings import Settings
    s = Settings(tmp_path / "s.json")
    s.set("discord.users", ["279205522970902528"])
    got = []
    c = discord.Connector(s, lambda m, icon: got.append(m.author_id))

    class Ipc:
        def command(self, *_a, **_k):
            return {"guild_id": None}
    c._handle(Ipc(), note())
    c._handle(Ipc(), note(author="1072121997942861824", channel="1158401050752061472"))
    assert got == ["279205522970902528"]


def test_cli_discord(capsys, monkeypatch):
    from traykit import cli
    monkeypatch.setattr(cli, "_reload_running_app", lambda: False)  # never touch a real Traykit
    from traykit.core.settings import Settings
    assert cli.main(["discord", "add-user", "279205522970902528"]) == 0
    assert cli.main(["discord", "add-server", "199737254929760256"]) == 0
    s = Settings()
    assert s.get("discord.users") == ["279205522970902528"]
    assert s.get("discord.guilds") == ["199737254929760256"]
    assert cli.main(["discord", "remove", "279205522970902528"]) == 0
    assert Settings().get("discord.users") == []
    assert cli.main(["discord", "status"]) == 0
    assert "199737254929760256" in capsys.readouterr().out
