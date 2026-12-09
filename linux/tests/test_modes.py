# SPDX-License-Identifier: GPL-3.0-or-later
import json

from traykit.core import modes
from traykit.core.settings import Settings


def test_normalize_fixes_hand_edited_modes():
    m = modes.normalize({"id": "../x", "name": "  Deep   work ", "icon": "rm -rf", "notifications": "some",
                         "apps": ["Claude", "claude", " ", "Discord"], "keep_awake": 1})
    assert m["name"] == "Deep work"
    assert m["icon"] == modes.DEFAULT_ICON
    assert m["notifications"] == modes.NOTIFY_ALL
    assert m["apps"] == ["Claude", "Discord"]
    assert m["keep_awake"] is True
    assert m["id"] != "../x" and m["id"].isalnum()


def test_rules():
    work = modes.normalize({"name": "Work", "notifications": "allowed", "apps": ["Claude"]})
    assert modes.allows(work, "claude") and not modes.allows(work, "Discord")
    assert not modes.allows(modes.normalize({"notifications": "none"}), "Claude")
    assert modes.allows(None, "anything")


def test_save_find_remove(tmp_path):
    s = Settings(tmp_path / "s.json")
    work = modes.save(s, modes.new("Work"))
    assert modes.find(s, "work")["id"] == work["id"]
    s.set("modes.active", work["id"])
    assert json.loads(modes.for_island(s))["active"] == work["id"]
    work["apps"] = ["Slack"]
    modes.save(s, work)
    assert len(modes.all_modes(s)) == 1 and modes.find(s, "Work")["apps"] == ["Slack"]
    modes.remove(s, work["id"])
    assert modes.all_modes(s) == [] and s.get("modes.active") == ""


def test_cli_mode(capsys, monkeypatch):
    from traykit import cli
    monkeypatch.setattr(cli, "_reload_running_app", lambda: False)  # never touch a real Traykit
    monkeypatch.setattr(cli, "_call_running_app", lambda *a: False)
    assert cli.main(["mode", "add", "Focus", "--only", "Claude, Discord", "--keep-awake"]) == 0
    assert cli.main(["mode", "on", "focus"]) == 0
    out = capsys.readouterr().out
    assert "Focus is on" in out
    assert cli.main(["mode", "list"]) == 0
    assert "* Focus: only Claude, Discord, keeps awake" in capsys.readouterr().out
    assert cli.main(["mode", "off"]) == 0
    assert modes.active(Settings()) is None
    assert cli.main(["mode", "remove", "Focus"]) == 0
    assert modes.all_modes(Settings()) == []
