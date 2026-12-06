# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-app volume through `pactl`, which talks to PulseAudio and PipeWire alike.

Volumes are percentages where 100 is unity gain; values above 100 boost.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from traykit.services import runner

NORM = 65536


@dataclass(frozen=True)
class Stream:
    index: int
    app: str
    title: str
    icon: str
    pid: int | None
    sink: int
    volume: int
    muted: bool
    corked: bool


@dataclass(frozen=True)
class Device:
    index: int
    name: str
    description: str
    volume: int
    muted: bool
    is_default: bool


def _percent(volume: dict) -> int:
    values = []
    for channel in (volume or {}).values():
        if isinstance(channel, dict) and isinstance(channel.get("value"), int):
            values.append(channel["value"])
    return round(100 * max(values) / NORM) if values else 0


def _loads(text: str) -> list:
    # pactl escapes some non-ASCII names badly; one broken record must not hide the rest.
    try:
        data = json.loads(text or "[]")
    except json.JSONDecodeError:
        cleaned = re.sub(r"[\x00-\x1f]", " ", text or "")
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            return []
    return data if isinstance(data, list) else []


def parse_streams(text: str) -> list[Stream]:
    streams = []
    for item in _loads(text):
        props = item.get("properties", {}) or {}
        if props.get("application.id") == "org.PulseAudio.pavucontrol":
            continue
        pid = props.get("application.process.id")
        app = (props.get("application.name") or props.get("application.process.binary")
               or props.get("node.name") or f"Stream {item.get('index')}")
        streams.append(Stream(
            index=int(item["index"]),
            app=app,
            title="" if props.get("media.name") in (None, "(null)") else props["media.name"],
            icon=props.get("application.icon_name") or props.get("application.process.binary") or "",
            pid=int(pid) if str(pid).isdigit() else None,
            sink=int(item.get("sink", -1)),
            volume=_percent(item.get("volume")),
            muted=bool(item.get("mute")),
            corked=bool(item.get("corked")),
        ))
    return streams


def parse_devices(text: str, default_name: str) -> list[Device]:
    devices = []
    for item in _loads(text):
        name = item.get("name", "")
        if name.endswith(".monitor"):
            continue
        devices.append(Device(int(item["index"]), name, item.get("description") or name,
                              _percent(item.get("volume")), bool(item.get("mute")),
                              name == default_name))
    return devices


class Mixer:
    def __init__(self, run=runner.run, boost_limit: int = 150):
        self._run = run
        self.boost_limit = boost_limit

    def _pactl(self, *args: str) -> str:
        return self._run(["pactl", *args])

    def streams(self) -> list[Stream]:
        return parse_streams(self._pactl("-f", "json", "list", "sink-inputs"))

    def outputs(self) -> list[Device]:
        default = self._pactl("get-default-sink").strip()
        return parse_devices(self._pactl("-f", "json", "list", "sinks"), default)

    def inputs(self) -> list[Device]:
        default = self._pactl("get-default-source").strip()
        return parse_devices(self._pactl("-f", "json", "list", "sources"), default)

    def _clamp(self, percent: int) -> int:
        return max(0, min(int(percent), self.boost_limit))

    def set_stream_volume(self, index: int, percent: int) -> None:
        self._pactl("set-sink-input-volume", str(index), f"{self._clamp(percent)}%")

    def set_stream_mute(self, index: int, muted: bool) -> None:
        self._pactl("set-sink-input-mute", str(index), "1" if muted else "0")

    def move_stream(self, index: int, sink_name: str) -> None:
        self._pactl("move-sink-input", str(index), sink_name)

    def set_output_volume(self, name: str, percent: int) -> None:
        self._pactl("set-sink-volume", name, f"{self._clamp(percent)}%")

    def set_output_mute(self, name: str, muted: bool) -> None:
        self._pactl("set-sink-mute", name, "1" if muted else "0")

    def set_default_output(self, name: str) -> None:
        self._pactl("set-default-sink", name)

    def set_default_input(self, name: str) -> None:
        self._pactl("set-default-source", name)

    def set_input_mute(self, name: str, muted: bool) -> None:
        self._pactl("set-source-mute", name, "1" if muted else "0")

    def toggle_mic_mute(self) -> bool:
        """Mute every input when any is live, otherwise unmute all. Returns the new state."""
        sources = self.inputs()
        target = any(not s.muted for s in sources)
        for source in sources:
            self.set_input_mute(source.name, target)
        return target

    def cycle_output(self) -> str | None:
        outputs = self.outputs()
        if len(outputs) < 2:
            return None
        current = next((i for i, d in enumerate(outputs) if d.is_default), -1)
        nxt = outputs[(current + 1) % len(outputs)]
        self.set_default_output(nxt.name)
        for stream in self.streams():
            self.move_stream(stream.index, nxt.name)
        return nxt.description
