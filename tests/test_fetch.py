from datetime import UTC, datetime
from pathlib import Path

import pytest

from kindle_newspaper.config import Category, Feed, FeedsConfig
from kindle_newspaper.fetch import fetch_all, parse_feed, reddit_article_url

FIXTURES = Path(__file__).parent / "fixtures"
RSS = (FIXTURES / "rss.xml").read_bytes()
ATOM = (FIXTURES / "atom.xml").read_bytes()
REDDIT_FEED = (FIXTURES / "reddit.xml").read_bytes()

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


def test_parse_rss_has_no_discussion_url():
    assert all(e.discussion_url is None for e in parse_feed(RSS, BLOG, TECH))


def test_reddit_link_post_uses_article_url():
    link, self_post, image = parse_feed(REDDIT_FEED, REDDIT, TECH)
    assert link.url == "https://blog.example.com/postgres-19?utm_source=reddit&id=7"
    assert link.discussion_url == (
        "https://www.reddit.com/r/programming/comments/aaa111/link_post/"
    )
    # Self-posts and Reddit-hosted images have no article: keep the thread.
    assert self_post.url == "https://www.reddit.com/r/programming/comments/bbb222/self_post/"
    assert self_post.discussion_url is None
    assert image.url == "https://www.reddit.com/r/programming/comments/ccc333/image_post/"
    assert image.discussion_url is None


THREAD = "https://www.reddit.com/r/x/comments/1/t/"


@pytest.mark.parametrize(
    ("thread", "content", "expected"),
    [
        (THREAD, '<a href="https://news.example/a">[link]</a>', "https://news.example/a"),
        (THREAD, '<a href="https://old.reddit.com/r/x/comments/1/t/">[link]</a>', None),
        (THREAD, '<a href="https://redd.it/abc">[link]</a>', None),
        (THREAD, '<a href="https://v.redd.it/vid">[link]</a>', None),
        (THREAD, '<a href="https://www.reddit.com/gallery/1">[link]</a>', None),
        (THREAD, '<a href="https://news.example/a">[comments]</a>', None),
        (THREAD, '<a href="/r/x/comments/1/t/">[link]</a>', None),
        (THREAD, "no anchors at all", None),
        # Only Reddit entries are rewritten, whatever their summary says.
        ("https://blog.example/p", '<a href="https://news.example/a">[link]</a>', None),
    ],
)
def test_reddit_article_url(thread, content, expected):
    assert reddit_article_url(thread, content) == expected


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
