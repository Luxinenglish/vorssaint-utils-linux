# SPDX-License-Identifier: GPL-3.0-or-later
import json
import stat

import pytest

from traykit.core import features
from traykit.core.settings import Settings


def test_defaults_and_persistence():
    s = Settings()
    assert s.get("clipboard.limit") == 50
    s.set("clipboard.limit", 10)
    assert Settings().get("clipboard.limit") == 10
    assert stat.S_IMODE(s.path.stat().st_mode) == 0o600


def test_install_keeps_catalog_order():
    s = Settings()
    s.apply_preset("developer")
    s.install("mixer")
    s.install("ports", False)
    order = [f.key for f in features.CATALOG]
    assert s.data["installed"] == sorted(s.data["installed"], key=order.index)
    assert s.is_installed("mixer") and not s.is_installed("ports")


def test_unknown_features_are_dropped(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"installed": ["mixer", "bogus"], "clipboard": {"limit": 5}}))
    s = Settings(p)
    assert s.data["installed"] == ["mixer"]
    assert s.get("clipboard.limit") == 5 and s.get("clipboard.ignore_secrets") is True


def test_export_import(tmp_path):
    s = Settings()
    s.set("monitor.interval_seconds", 5)
    s.export_to(tmp_path / "backup.json")
    s.set("monitor.interval_seconds", 1)
    s.import_from(tmp_path / "backup.json")
    assert s.get("monitor.interval_seconds") == 5
    (tmp_path / "bad.json").write_text("[]")
    with pytest.raises(ValueError):
        s.import_from(tmp_path / "bad.json")
