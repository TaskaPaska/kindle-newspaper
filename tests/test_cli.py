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
    assert "tech: 0 new articles" in capsys.readouterr().out
    assert (tmp_path / "k.db").exists()


def test_collect_reports_calm_filter(tmp_path, capsys):
    feeds = tmp_path / "feeds.yaml"
    feeds.write_text("global_cap: 5\ncategories:\n  - {id: tech, name: Tech, cap: 2}\n")
    args = ["collect", "--feeds", str(feeds), "--db", str(tmp_path / "k.db")]
    assert main([*args, "--drop-log", str(tmp_path / "dropped.log")]) == 0
    assert "calm filter (keywords) dropped: 0" in capsys.readouterr().out


def test_collect_reports_bad_calm_backend(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("CALM_BACKEND", "nope")
    feeds = tmp_path / "feeds.yaml"
    feeds.write_text("global_cap: 5\ncategories:\n  - {id: tech, name: Tech, cap: 2}\n")
    assert main(["collect", "--feeds", str(feeds), "--db", str(tmp_path / "k.db")]) == 2
    assert "unknown CALM_BACKEND" in capsys.readouterr().out


def test_calm_check(capsys):
    assert main(["calm-check", "Stray dogs poisoned in park"]) == 0
    assert "drop: strict:animal-cruelty" in capsys.readouterr().out
    assert main(["calm-check", "PostgreSQL 18 makes vacuum faster"]) == 0
    assert "keep (keywords)" in capsys.readouterr().out
