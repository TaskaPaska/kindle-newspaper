from pathlib import Path

import pytest

from kindle_newspaper.extract import (
    DUPLICATE,
    NO_TEXT,
    SEEN_CONTENT,
    SEEN_URL,
    collect,
    extract_text,
    mark_delivered,
    strip_html,
)
from kindle_newspaper.fetch import Entry
from kindle_newspaper.store import SeenStore

ARTICLE = (Path(__file__).parent / "fixtures" / "article.html").read_bytes()
LONG_SUMMARY = "<p>" + "A calm summary sentence about databases. " * 8 + "</p>"


def entry(url: str, summary: str = "", title: str = "Title") -> Entry:
    return Entry(
        title=title, url=url, category="tech", source="test", published=None, summary=summary
    )


class FakeWeb:
    """Serves fixture pages by URL and records which URLs were requested."""

    def __init__(self, pages: dict[str, bytes]):
        self.pages = pages
        self.requested: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.requested.append(url)
        if url not in self.pages:
            raise RuntimeError("404")
        return self.pages[url]


@pytest.fixture
def store():
    with SeenStore(":memory:") as s:
        yield s


def test_extract_text_keeps_article_drops_boilerplate():
    text = extract_text(ARTICLE, "https://news.example/pg19")
    assert text is not None
    assert "rewritten" in text and "pg_upgrade" in text
    for junk in ("Buy our course", "First!", "All rights reserved", "About"):
        assert junk not in text


def test_strip_html():
    assert strip_html("<p>Fish &amp; chips</p><script>x()</script> <b>now</b>") == (
        "Fish & chips now"
    )


def test_collect_full_text(store):
    web = FakeWeb({"https://news.example/pg19": ARTICLE})
    result = collect([entry("https://news.example/pg19")], store, get=web)
    assert len(result.articles) == 1
    article = result.articles[0]
    assert article.full_text
    assert "vacuum" in article.text
    assert not result.skipped


def test_collect_falls_back_to_summary(store):
    web = FakeWeb({})
    result = collect([entry("https://down.example/x", summary=LONG_SUMMARY)], store, get=web)
    assert len(result.articles) == 1
    assert not result.articles[0].full_text
    assert result.articles[0].text.startswith("A calm summary")


def test_collect_skips_when_no_usable_text(store):
    result = collect([entry("https://down.example/x", summary="short")], store, get=FakeWeb({}))
    assert result.articles == []
    assert result.skipped[NO_TEXT] == 1


def test_collect_dedups_within_one_run(store):
    web = FakeWeb({"https://news.example/pg19": ARTICLE, "https://mirror.example/pg": ARTICLE})
    entries = [
        entry("https://news.example/pg19"),
        entry("https://www.news.example/pg19/?utm_source=reddit"),  # same URL
        entry("https://mirror.example/pg"),  # same text, other URL
    ]
    result = collect(entries, store, get=web)
    assert len(result.articles) == 1
    assert result.skipped[DUPLICATE] == 2


def test_delivered_articles_are_skipped_next_time(store):
    web = FakeWeb({"https://news.example/pg19": ARTICLE, "https://mirror.example/pg": ARTICLE})
    first = collect([entry("https://news.example/pg19")], store, get=web)
    mark_delivered(first.articles, store)

    web.requested.clear()
    again = collect(
        [entry("https://news.example/pg19"), entry("https://mirror.example/pg")], store, get=web
    )
    assert again.articles == []
    assert again.skipped[SEEN_URL] == 1
    assert again.skipped[SEEN_CONTENT] == 1
    # the seen URL is not downloaded again
    assert web.requested == ["https://mirror.example/pg"]


def test_collect_does_not_mark_seen(store):
    web = FakeWeb({"https://news.example/pg19": ARTICLE})
    collect([entry("https://news.example/pg19")], store, get=web)
    assert store.count() == 0


def test_reddit_link_post_downloads_the_article_not_the_thread(store):
    thread = "https://www.reddit.com/r/programming/comments/aaa111/link_post/"
    reddit = Entry(
        title="Postgres 19",
        url="https://news.example/pg19",
        category="tech",
        source="r/programming",
        published=None,
        summary="",
        discussion_url=thread,
    )
    blog = entry("https://news.example/pg19/?utm_source=rss")
    web = FakeWeb({"https://news.example/pg19": ARTICLE})
    result = collect([reddit, blog], store, get=web)
    assert web.requested == ["https://news.example/pg19"]
    assert [a.entry.discussion_url for a in result.articles] == [thread]
    # Same article posted on Reddit and in a blog feed shows up once.
    assert result.skipped[DUPLICATE] == 1
