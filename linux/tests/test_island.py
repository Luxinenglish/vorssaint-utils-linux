# SPDX-License-Identifier: GPL-3.0-or-later
"""Loads the GNOME Shell island in a headless shell, when gnome-shell is installed."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "gnome-extension" / "traykit-island@luxinenglish.github.io"


def test_metadata():
    meta = json.loads((EXT / "metadata.json").read_text())
    assert meta["uuid"] == EXT.name
    assert all(v.isdigit() and int(v) >= 45 for v in meta["shell-version"])
    assert (EXT / "extension.js").is_file() and (EXT / "stylesheet.css").is_file()


@pytest.mark.skipif(not shutil.which("gnome-shell") or not shutil.which("dbus-run-session"),
                    reason="needs gnome-shell and dbus-run-session")
def test_island_in_headless_shell(tmp_path):
    proc = subprocess.run([str(ROOT / "tools" / "island-headless.sh"), str(tmp_path)],
                          capture_output=True, text=True, timeout=180)
    if proc.returncode == 77:
        pytest.skip("GNOME Shell cannot start in this environment (no logind or system bus)")
    log = (tmp_path / "shell.log").read_text(errors="replace") if (tmp_path / "shell.log").exists() else ""
    assert proc.returncode == 0, proc.stdout + proc.stderr + log[-4000:]
    for name in ("1-pill", "2-alert", "3-timer", "4-card", "5-message", "6-notifications"):
        assert (tmp_path / f"{name}.png").stat().st_size > 1000
