import pytest

from kindle_newspaper import __version__
from kindle_newspaper.cli import main


def test_main_prints_help(capsys):
    assert main([]) == 0
    assert "kindle-newspaper" in capsys.readouterr().out


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out
