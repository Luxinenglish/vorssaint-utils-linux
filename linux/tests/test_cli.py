# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from traykit import cli


def test_selftest_passes(capsys):
    assert cli.main(["--selftest"]) == 0
    assert "selftest passed" in capsys.readouterr().out


def test_clean_url_argument(capsys):
    assert cli.main(["clean-url", "https://a.com/x?fbclid=1"]) == 0
    assert capsys.readouterr().out.strip() == "https://a.com/x"
    assert cli.main(["clean-url", "nope"]) == 1


def test_version(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert "Traykit" in capsys.readouterr().out
