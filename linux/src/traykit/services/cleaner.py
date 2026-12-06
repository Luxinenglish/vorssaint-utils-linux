# SPDX-License-Identifier: GPL-3.0-or-later
"""Find space that can be reclaimed safely and reclaim it.

Only the contents of known cache and trash folders in the user's home are
touched. Symbolic links are removed as links and never followed, and nothing
outside the home directory is ever deleted.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Target:
    key: str
    title: str
    path: Path
    size: int


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def candidates(home: Path | None = None) -> list[tuple[str, str, Path]]:
    home = home or _home()
    cache = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return [
        ("thumbnails", "Thumbnails", cache / "thumbnails"),
        ("trash", "Trash", data / "Trash"),
        ("pip", "pip cache", cache / "pip"),
        ("npm", "npm cache", home / ".npm" / "_cacache"),
        ("yarn", "Yarn cache", cache / "yarn"),
        ("cargo", "Cargo downloads", home / ".cargo" / "registry" / "cache"),
        ("go", "Go build cache", cache / "go-build"),
        ("gradle", "Gradle caches", home / ".gradle" / "caches"),
        ("browsers", "Browser caches", cache / "mozilla"),
        ("chromium", "Chromium caches", cache / "chromium"),
        ("chrome", "Chrome caches", cache / "google-chrome"),
    ]


def tree_size(path: Path) -> int:
    total = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += entry.stat(follow_symlinks=False).st_blocks * 512
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def scan(home: Path | None = None) -> list[Target]:
    result = []
    for key, title, path in candidates(home):
        if path.is_dir() and not path.is_symlink():
            size = tree_size(path)
            if size:
                result.append(Target(key, title, path, size))
    return sorted(result, key=lambda t: t.size, reverse=True)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve())
        return True
    except ValueError:
        return False


def empty(target: Target, home: Path | None = None) -> int:
    """Delete everything inside `target.path`; returns the bytes freed."""
    home = home or _home()
    folder = target.path
    if folder.is_symlink() or not _inside(folder, home) or folder.resolve() == home.resolve():
        raise PermissionError(f"refusing to clean {folder}")
    before = tree_size(folder)
    for entry in list(folder.iterdir()):
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
        except OSError:
            continue
    if target.key == "trash":  # keep the layout the desktop expects
        for sub in ("files", "info"):
            (folder / sub).mkdir(exist_ok=True)
    return max(0, before - tree_size(folder))
