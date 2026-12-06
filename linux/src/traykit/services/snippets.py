# SPDX-License-Identifier: GPL-3.0-or-later
"""Saved text snippets with placeholders expanded at copy time."""

from __future__ import annotations

import datetime as _dt
import uuid
from dataclasses import asdict, dataclass, field

from traykit.core import paths, storage


@dataclass
class Snippet:
    title: str
    text: str
    keyword: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)


def expand(text: str, now: _dt.datetime | None = None, clipboard: str = "") -> str:
    """Replace {date}, {time}, {datetime} and {clipboard}. `{{` is a literal brace."""
    now = now or _dt.datetime.now()
    values = {
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "datetime": now.strftime("%Y-%m-%d %H:%M"),
        "clipboard": clipboard,
    }
    out, i = [], 0
    while i < len(text):
        if text.startswith("{{", i):
            out.append("{")
            i += 2
            continue
        if text[i] == "{":
            end = text.find("}", i)
            name = text[i + 1:end] if end > 0 else ""
            if name in values:
                out.append(values[name])
                i = end + 1
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


class Library:
    def __init__(self, path=None):
        self.path = path or paths.data_dir() / "snippets.json"
        raw = storage.read_json(self.path, [])
        self.items = [Snippet(**{k: v for k, v in item.items() if k in Snippet.__dataclass_fields__})
                      for item in raw if isinstance(item, dict) and "title" in item and "text" in item]

    def save(self) -> None:
        storage.write_json(self.path, [asdict(s) for s in self.items])

    def add(self, title: str, text: str, keyword: str = "") -> Snippet:
        snippet = Snippet(title.strip() or text.strip()[:30], text, keyword.strip())
        self.items.append(snippet)
        self.save()
        return snippet

    def update(self, snippet_id: str, **changes) -> None:
        for s in self.items:
            if s.id == snippet_id:
                for k, v in changes.items():
                    setattr(s, k, v)
        self.save()

    def remove(self, snippet_id: str) -> None:
        self.items = [s for s in self.items if s.id != snippet_id]
        self.save()

    def find(self, keyword: str) -> Snippet | None:
        return next((s for s in self.items if s.keyword and s.keyword == keyword), None)
