# SPDX-License-Identifier: GPL-3.0-or-later
import datetime as dt

import pytest

from traykit.services import clipboard, keepawake, snippets


class FakeChild:
    def __init__(self, args, **_):
        self.args, self.alive = args, True

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.alive = False

    def wait(self, timeout=None):
        return 0


def test_keepawake_lifecycle(monkeypatch):
    monkeypatch.setattr(keepawake.runner, "available", lambda _: True)
    t = [0.0]
    children = []
    ka = keepawake.KeepAwake(popen=lambda a, **k: children.append(FakeChild(a)) or children[-1],
                             clock=lambda: t[0])
    assert not ka.active
    ka.start("system", minutes=1)
    assert ka.active and "--what=idle:sleep" in children[0].args
    assert ka.remaining() == 60
    t[0] = 61
    assert not ka.active and not children[0].alive
    assert ka.toggle() is True and ka.toggle() is False
    with pytest.raises(ValueError):
        ka.start("bogus")


def test_history_dedup_limit_and_pins():
    t = [0]

    def clock():
        t[0] += 1
        return t[0]

    h = clipboard.History(limit=2, clock=clock)
    assert h.add("a") and h.add("b")
    assert not h.add("b") and not h.add("   ")
    h.pin(1)  # pin "a"
    h.add("c")
    h.add("d")
    assert [e.text for e in h.entries] == ["d", "c", "a"]
    h.add("a")  # re-copy keeps the pin and moves it to the top
    assert h.entries[0].text == "a" and h.entries[0].pinned
    assert [e.text for e in clipboard.History(limit=2).entries] == ["a", "d", "c"]
    assert [i for i, _ in h.search("D")] == [1]
    h.clear()
    assert [e.text for e in h.entries] == ["a"]


def test_history_skips_secrets():
    h = clipboard.History()
    assert not h.add("ghp_" + "x" * 36)
    assert not h.add("-----BEGIN OPENSSH PRIVATE KEY-----\nabc")
    assert h.add("ordinary text")
    h.ignore_secrets = False
    assert h.add("sk-" + "a" * 30)


def test_polling_watcher_skips_initial_content():
    reads = iter(["start", "start", "new", None, "new", "newer"])
    got = []
    w = clipboard.PollingWatcher(got.append, read=lambda: next(reads))
    for _ in range(6):
        w.poll_once()
    assert got == ["new", "newer"]


def test_snippet_expansion_and_library():
    now = dt.datetime(2026, 12, 6, 9, 5)
    assert snippets.expand("{date} {time} {{x} {nope} {clipboard}", now, "C") == "2026-12-06 09:05 {x} {nope} C"
    lib = snippets.Library()
    s = lib.add("", "  Hello there, friend  ", ";hi")
    assert s.title == "Hello there, friend"
    lib.update(s.id, text="Bye")
    again = snippets.Library()
    assert again.find(";hi").text == "Bye"
    again.remove(s.id)
    assert snippets.Library().items == []
