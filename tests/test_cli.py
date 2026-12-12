import sys

import pytest

import main


def test_cli_exits_nonzero_on_error(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["main.py", "not a url"])
    with pytest.raises(SystemExit) as exc:
        main.main()
    assert exc.value.code == 1
    assert "Error" in capsys.readouterr().err
