from datetime import UTC, datetime

import pytest

from kindle_newspaper.store import SeenStore, content_hash, normalize_url


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("https://www.example.com/post/", "https://example.com/post"),
        ("http://Example.com/post#top", "https://example.com/post"),
        ("https://example.com/post?utm_source=rss&utm_medium=feed", "https://example.com/post"),
        ("https://example.com/p?b=2&a=1&fbclid=x", "https://example.com/p?a=1&b=2"),
    ],
)
def test_normalize_url_same_article(a, b):
    assert normalize_url(a) == normalize_url(b)


def test_normalize_url_keeps_meaningful_query():
    assert normalize_url("https://example.com/item?id=1") != normalize_url(
        "https://example.com/item?id=2"
    )


def test_content_hash_ignores_case_punctuation_whitespace():
    assert content_hash("Hello,  World!\n\nSecond line.") == content_hash("hello world second line")
    assert content_hash("hello world") != content_hash("hello there")


def test_mark_and_check_seen(tmp_path):
    db = tmp_path / "sub" / "kindle.db"
    with SeenStore(db) as store:
        assert not store.url_seen("https://example.com/a")
        store.mark_seen("https://www.example.com/a/", "h1", "A", "tech")
        assert store.url_seen("https://example.com/a?utm_source=x")
        assert store.hash_seen("h1")
        assert not store.hash_seen("h2")
    # persists across connections
    with SeenStore(db) as store:
        assert store.count() == 1
        store.mark_seen(
            "https://example.com/a", "h1", "A", "tech", datetime(2026, 1, 1, tzinfo=UTC)
        )
        assert store.count() == 1
