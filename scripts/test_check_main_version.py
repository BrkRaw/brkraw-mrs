import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import check_main_version as mod  # noqa: E402


def test_final_passes():
    assert mod.is_final("1.2.3")


@pytest.mark.parametrize("v", ["1.2.3a1", "1.2.3b2", "1.2.3rc1", "1.2.3.dev1", "1.2.3.post1"])
def test_not_final(v):
    assert not mod.is_final(v)


def test_cli_exit_codes(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["x", "--version", "1.0.0"])
    assert mod.main() == 0
    monkeypatch.setattr(sys, "argv", ["x", "--version", "1.0.0rc1"])
    assert mod.main() == 1
