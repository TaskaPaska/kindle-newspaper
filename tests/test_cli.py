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


def test_fetch_reports_bad_config(tmp_path, capsys):
    bad = tmp_path / "feeds.yaml"
    bad.write_text("global_cap: 0\ncategories: []\n")
    assert main(["fetch", "--feeds", str(bad)]) == 2
    assert "global_cap" in capsys.readouterr().out
