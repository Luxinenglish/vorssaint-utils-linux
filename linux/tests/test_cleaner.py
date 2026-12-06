# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from traykit.services import cleaner


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "user"
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    (h / ".cache" / "thumbnails" / "large").mkdir(parents=True)
    (h / ".cache" / "thumbnails" / "large" / "a.png").write_bytes(b"x" * 10000)
    (h / ".local" / "share" / "Trash" / "files").mkdir(parents=True)
    (h / ".local" / "share" / "Trash" / "files" / "old.txt").write_bytes(b"y" * 5000)
    return h


def test_scan_and_empty(home, tmp_path):
    outside = tmp_path / "precious"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    (home / ".cache" / "thumbnails" / "link").symlink_to(outside)
    targets = {t.key: t for t in cleaner.scan()}
    assert set(targets) == {"thumbnails", "trash"}
    assert cleaner.empty(targets["thumbnails"]) > 0
    assert list((home / ".cache" / "thumbnails").iterdir()) == []
    assert (outside / "keep.txt").exists()
    cleaner.empty(targets["trash"])
    assert sorted(p.name for p in (home / ".local" / "share" / "Trash").iterdir()) == ["files", "info"]


def test_refuses_outside_home(home, tmp_path):
    bad = cleaner.Target("x", "x", tmp_path, 1)
    with pytest.raises(PermissionError):
        cleaner.empty(bad)
    with pytest.raises(PermissionError):
        cleaner.empty(cleaner.Target("x", "x", home, 1))
