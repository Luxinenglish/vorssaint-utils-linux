# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs the GUI smoke test off screen, when the virtual display tools exist."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("gtk4-broadwayd") or not shutil.which("dbus-run-session"),
                    reason="needs gtk4-broadwayd and dbus-run-session")
def test_every_page_opens_headless():
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
    except (ImportError, ValueError):
        pytest.skip("GTK 4 / libadwaita bindings not installed")
    proc = subprocess.run([str(ROOT / "tools" / "headless.sh"), sys.executable, str(ROOT / "tests" / "gui_smoke.py")],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
