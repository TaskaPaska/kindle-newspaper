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


def test_collect_reports_bad_config(tmp_path, capsys):
    bad = tmp_path / "feeds.yaml"
    bad.write_text("categories: []\n")
    assert main(["collect", "--feeds", str(bad), "--db", str(tmp_path / "k.db")]) == 2
    assert "global_cap" in capsys.readouterr().out


def test_collect_with_no_feeds(tmp_path, capsys):
    feeds = tmp_path / "feeds.yaml"
    feeds.write_text("global_cap: 5\ncategories:\n  - {id: tech, name: Tech, cap: 2}\n")
    assert main(["collect", "--feeds", str(feeds), "--db", str(tmp_path / "k.db")]) == 0
    out = capsys.readouterr().out
    assert "tech: 0 new articles, 0 selected" in out
    assert ": 0 articles" in out
    assert (tmp_path / "k.db").exists()
