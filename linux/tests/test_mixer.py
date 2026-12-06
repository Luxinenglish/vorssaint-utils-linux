# SPDX-License-Identifier: GPL-3.0-or-later
import json

from traykit.services import mixer

STREAMS = json.dumps([
    {"index": 7, "sink": 3, "mute": False, "corked": False,
     "volume": {"front-left": {"value": 65536}, "front-right": {"value": 32768}},
     "properties": {"application.name": "Firefox", "application.process.id": "42",
                    "media.name": "Video", "application.icon_name": "firefox"}},
    {"index": 8, "sink": 3, "mute": True, "corked": True, "volume": {"mono": {"value": 98304}},
     "properties": {"application.process.binary": "mpv"}},
    {"index": 9, "sink": 3, "volume": {}, "properties": {"application.id": "org.PulseAudio.pavucontrol"}},
])
SINKS = json.dumps([
    {"index": 1, "name": "speakers", "description": "Speakers", "mute": False,
     "volume": {"mono": {"value": 65536}}},
    {"index": 2, "name": "headset", "description": "Headset", "mute": False,
     "volume": {"mono": {"value": 0}}},
])
SOURCES = json.dumps([
    {"index": 5, "name": "mic", "description": "Mic", "mute": False, "volume": {}},
    {"index": 6, "name": "speakers.monitor", "description": "Monitor", "mute": False, "volume": {}},
])


class FakePactl:
    def __init__(self):
        self.calls = []
        self.default = "speakers"

    def __call__(self, args):
        assert args[0] == "pactl"
        rest = args[1:]
        self.calls.append(rest)
        if rest == ["-f", "json", "list", "sink-inputs"]:
            return STREAMS
        if rest == ["-f", "json", "list", "sinks"]:
            return SINKS
        if rest == ["-f", "json", "list", "sources"]:
            return SOURCES
        if rest == ["get-default-sink"]:
            return self.default + "\n"
        if rest == ["get-default-source"]:
            return "mic\n"
        return ""


def test_parse_streams():
    s = mixer.parse_streams(STREAMS)
    assert [x.app for x in s] == ["Firefox", "mpv"]
    assert s[0].volume == 100 and s[0].pid == 42 and s[0].title == "Video"
    assert s[1].volume == 150 and s[1].muted and s[1].pid is None


def test_bad_json_is_empty():
    assert mixer.parse_streams("not json") == []


def test_outputs_and_default():
    m = mixer.Mixer(run=FakePactl())
    outs = m.outputs()
    assert [(d.name, d.is_default) for d in outs] == [("speakers", True), ("headset", False)]
    assert [d.name for d in m.inputs()] == ["mic"]


def test_volume_clamped_to_boost_limit():
    fake = FakePactl()
    m = mixer.Mixer(run=fake, boost_limit=120)
    m.set_stream_volume(7, 300)
    m.set_output_volume("speakers", -5)
    assert fake.calls[-2] == ["set-sink-input-volume", "7", "120%"]
    assert fake.calls[-1] == ["set-sink-volume", "speakers", "0%"]


def test_cycle_output_moves_streams():
    fake = FakePactl()
    assert mixer.Mixer(run=fake).cycle_output() == "Headset"
    assert ["set-default-sink", "headset"] in fake.calls
    assert ["move-sink-input", "7", "headset"] in fake.calls


def test_toggle_mic_mute():
    fake = FakePactl()
    assert mixer.Mixer(run=fake).toggle_mic_mute() is True
    assert fake.calls[-1] == ["set-source-mute", "mic", "1"]
