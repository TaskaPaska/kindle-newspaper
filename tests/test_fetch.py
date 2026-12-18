from datetime import UTC, datetime
from pathlib import Path

import pytest

from kindle_newspaper.config import Category, Feed, FeedsConfig
from kindle_newspaper.fetch import fetch_all, parse_feed

FIXTURES = Path(__file__).parent / "fixtures"
RSS = (FIXTURES / "rss.xml").read_bytes()
ATOM = (FIXTURES / "atom.xml").read_bytes()

TECH = Category(id="tech", name="Tech", cap=3)
BLOG = Feed(name="Example blog", url="https://example.com/rss")
REDDIT = Feed(name="r/programming", url="https://reddit.example/atom")


def test_parse_rss():
    entries = parse_feed(RSS, BLOG, TECH)
    assert [e.title for e in entries] == ["First post", "Second post without date"]
    first = entries[0]
    assert first.url == "https://example.com/first"
    assert first.category == "tech"
    assert first.source == "Example blog"
    assert first.summary == "Summary of the first post."
    assert first.published == datetime(2026, 12, 17, 6, 30, tzinfo=UTC)
    assert entries[1].published is None


def test_parse_atom_skips_blank_titles():
    entries = parse_feed(ATOM, REDDIT, TECH)
    assert len(entries) == 1
    assert entries[0].url == "https://www.reddit.com/r/programming/comments/abc123/example/"
    assert entries[0].published == datetime(2026, 12, 17, 7, 15, tzinfo=UTC)


def test_parse_garbage_raises():
    with pytest.raises(ValueError, match="not a valid feed"):
        parse_feed(b"<html><body>not a feed", BLOG, TECH)


def test_fetch_all_keeps_going_when_a_feed_fails():
    broken = Feed(name="Broken", url="https://broken.example/rss")
    config = FeedsConfig(
        global_cap=10,
        categories=[
            Category(id="tech", name="Tech", cap=3, feeds=[broken, BLOG]),
            Category(id="dev", name="Dev", cap=3, feeds=[REDDIT]),
        ],
    )
    pages = {BLOG.url: RSS, REDDIT.url: ATOM}

    def fake_get(url: str) -> bytes:
        if url not in pages:
            raise ConnectionError("boom")
        return pages[url]

    result = fetch_all(config, get=fake_get)
    assert [(e.category, e.source) for e in result.entries] == [
        ("tech", "Example blog"),
        ("tech", "Example blog"),
        ("dev", "r/programming"),
    ]
    assert len(result.errors) == 1
    assert result.errors[0].source == "Broken"
    assert "boom" in result.errors[0].error
