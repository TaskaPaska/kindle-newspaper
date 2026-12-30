import json
import shutil
import subprocess
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from kindle_newspaper.cli import main
from kindle_newspaper.config import FeedsConfig
from kindle_newspaper.epub import (
    ISSUE_ENV,
    OUTPUT_PROFILE,
    RECIPE_PATH,
    BuildError,
    article_html,
    build_epub,
    write_issue,
)
from kindle_newspaper.extract import Article
from kindle_newspaper.fetch import Entry
from kindle_newspaper.store import content_hash

SAMPLE_ISSUE = Path(__file__).parent / "fixtures" / "sample_issue"
DAY = date(2026, 12, 30)

CONFIG = FeedsConfig.model_validate(
    {
        "global_cap": 10,
        "categories": [
            {"id": "software-dev", "name": "Software development", "cap": 3},
            {"id": "technology", "name": "Technology", "cap": 3},
            {"id": "economics", "name": "Economics", "cap": 3},
        ],
    }
)


def article(
    title: str,
    category: str = "technology",
    text: str = "First paragraph.\nSecond paragraph.",
    full: bool = True,
) -> Article:
    e = Entry(
        title=title,
        url=f"https://example.com/{title.lower().replace(' ', '-')}",
        category=category,
        source="Example",
        published=datetime(2026, 12, 30, 5, 0, tzinfo=UTC),
        summary="",
    )
    return Article(e, text, content_hash(text), full)


def read_issue(folder: Path) -> dict:
    return json.loads((folder / "issue.json").read_text(encoding="utf-8"))


def test_sections_follow_feeds_yaml_order_and_skip_empty(tmp_path):
    arts = [
        article("Rates explained", "economics"),
        article("New e-ink panel", "technology"),
        article("Second tech story", "technology"),
    ]
    info = write_issue(arts, CONFIG, tmp_path, DAY)
    issue = read_issue(tmp_path)
    assert [s["title"] for s in issue["sections"]] == ["Technology", "Economics"]
    assert [a["title"] for a in issue["sections"][0]["articles"]] == [
        "New e-ink panel",
        "Second tech story",
    ]
    assert issue["date"] == "2026-12-30"
    assert (info.sections, info.articles) == (2, 3)


def test_unknown_category_goes_last_as_other(tmp_path):
    write_issue(
        [article("Odd one", "gardening"), article("Tech", "technology")], CONFIG, tmp_path, DAY
    )
    assert [s["title"] for s in read_issue(tmp_path)["sections"]] == ["Technology", "Other"]


def test_each_article_gets_a_file(tmp_path):
    write_issue([article("A"), article("B")], CONFIG, tmp_path, DAY)
    files = [a["file"] for a in read_issue(tmp_path)["sections"][0]["articles"]]
    assert files == ["articles/001.html", "articles/002.html"]
    assert "<h1>B</h1>" in (tmp_path / files[1]).read_text(encoding="utf-8")


def test_rewriting_an_issue_removes_old_article_files(tmp_path):
    write_issue([article("A"), article("B"), article("C")], CONFIG, tmp_path, DAY)
    write_issue([article("D")], CONFIG, tmp_path, DAY)
    assert sorted(p.name for p in (tmp_path / "articles").iterdir()) == ["001.html"]


def test_description_is_short_and_cut_at_a_word(tmp_path):
    long_text = "word " * 100
    write_issue([article("Long", text=long_text)], CONFIG, tmp_path, DAY)
    desc = read_issue(tmp_path)["sections"][0]["articles"][0]["description"]
    assert len(desc) <= 161
    assert desc.endswith("word…")


def test_article_html_escapes_and_splits_paragraphs():
    page = article_html(article("Tom & Jerry <3", text="a < b\n\nc > d"))
    assert "<h1>Tom &amp; Jerry &lt;3</h1>" in page
    assert "<p>a &lt; b</p>\n<p>c &gt; d</p>" in page
    assert "Example · 30 Dec 2026" in page
    assert 'href="https://example.com/tom-&amp;-jerry-&lt;3"' in page


def test_article_html_marks_summary_only():
    assert "summary only" in article_html(article("S", full=False))
    assert "summary only" not in article_html(article("F"))


class FakeRun:
    def __init__(self, returncode: int = 0, stderr: str = "", write: bool = True):
        self.returncode, self.stderr, self.write = returncode, stderr, write
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, cmd, env, **kwargs):
        self.calls.append((cmd, env))
        if self.write:
            Path(cmd[2]).write_bytes(b"epub")
        return subprocess.CompletedProcess(cmd, self.returncode, "", self.stderr)


def test_build_passes_issue_folder_and_kindle_profile(tmp_path):
    run = FakeRun()
    out = build_epub(SAMPLE_ISSUE, tmp_path / "x" / "paper.epub", run=run)
    cmd, env = run.calls[0]
    assert cmd[:3] == ["ebook-convert", str(RECIPE_PATH), str(out)]
    assert cmd[3:] == ["--output-profile", OUTPUT_PROFILE]
    assert env[ISSUE_ENV] == str(SAMPLE_ISSUE.resolve())
    assert out.read_bytes() == b"epub"


def test_build_reports_calibre_errors(tmp_path):
    run = FakeRun(returncode=1, stderr="line\nValueError: the issue has no articles", write=False)
    with pytest.raises(BuildError, match="(?s)exit 1.*no articles"):
        build_epub(SAMPLE_ISSUE, tmp_path / "paper.epub", run=run)


def test_build_needs_issue_json(tmp_path):
    with pytest.raises(BuildError, match="no issue.json"):
        build_epub(tmp_path, tmp_path / "paper.epub", run=FakeRun())


def test_build_fails_if_output_missing(tmp_path):
    with pytest.raises(BuildError, match="missing"):
        build_epub(SAMPLE_ISSUE, tmp_path / "paper.epub", run=FakeRun(write=False))


def test_cli_build_epub_without_issue(tmp_path, capsys):
    assert main(["build-epub", str(tmp_path), "-o", str(tmp_path / "p.epub")]) == 1
    assert "no issue.json" in capsys.readouterr().out


def test_sample_issue_matches_the_writer_format():
    issue = read_issue(SAMPLE_ISSUE)
    for section in issue["sections"]:
        for a in section["articles"]:
            assert (SAMPLE_ISSUE / a["file"]).is_file()


@pytest.mark.skipif(shutil.which("ebook-convert") is None, reason="Calibre not installed")
def test_real_calibre_build(tmp_path):
    issue_dir = tmp_path / "issue"
    arts = [
        article("Calm tech story", "technology", "Paragraph one.\n" * 20),
        article("Calm econ story", "economics", "Paragraph two.\n" * 20),
    ]
    write_issue(arts, CONFIG, issue_dir, DAY, title="Test Paper")
    out = build_epub(issue_dir, tmp_path / "paper.epub")

    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        ncx = z.read("toc.ncx").decode()
        opf = z.read("content.opf").decode()
        pages = [z.read(n).decode() for n in names if "/article_" in n and n.endswith(".html")]
    for title in ["Test Paper", "Technology", "Economics", "Calm tech story", "Calm econ story"]:
        assert title in ncx
    assert "periodical:newspaper" in opf
    assert len(pages) == 2
    assert not any(str(tmp_path) in p for p in pages)  # no local paths in the book
    assert (issue_dir / "articles" / "001.html").is_file()  # Calibre left the issue alone
