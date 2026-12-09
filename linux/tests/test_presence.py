# SPDX-License-Identifier: GPL-3.0-or-later
from traykit.services import presence

TRACK = {"player": "deezer", "title": "Remontada", "artist": "Bigflo & Oli", "album": "La cour des grands",
         "art": "https://e-cdns-images.dzcdn.net/images/cover/x/500x500.jpg",
         "url": "https://www.deezer.com/track/1", "length": 260_000_000, "position": 30_000_000, "playing": True}


def test_activity_listening():
    act = presence.activity(TRACK, now=1000.0)
    assert act["type"] == 2 and act["details"] == "Remontada" and act["state"] == "Bigflo & Oli"
    assert act["name"] == "Remontada" and act["status_display_type"] == 0  # "Listening to Remontada"
    assert act["timestamps"] == {"start": 1_000_000 - 30_000, "end": 1_000_000 - 30_000 + 260_000}
    assert act["assets"] == {"large_image": TRACK["art"], "large_text": "La cour des grands"}
    assert act["buttons"] == [{"label": "Listen on Deezer", "url": "https://www.deezer.com/track/1"}]


def test_activity_cleared_or_trimmed():
    assert presence.activity({**TRACK, "playing": False}) is None
    assert presence.activity({**TRACK, "title": "  "}) is None
    assert presence.activity(None) is None
    act = presence.activity({**TRACK, "art": "file:///tmp/cover.jpg", "url": "", "length": 0, "title": "X"})
    assert "assets" not in act and "buttons" not in act and "timestamps" not in act
    assert act["details"] == "X "  # Discord wants two characters


def test_players_filter():
    assert presence.wanted(TRACK, ["Deezer"])
    assert not presence.wanted({**TRACK, "player": "firefox"}, ["deezer"])
    assert presence.wanted({**TRACK, "player": "firefox"}, [])
