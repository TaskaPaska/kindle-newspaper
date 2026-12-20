"""Turn feed entries into full-text articles and drop the ones already delivered."""

import html
import logging
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

import trafilatura

from kindle_newspaper.fetch import Entry, Getter, http_get
from kindle_newspaper.store import SeenStore, content_hash, normalize_url

log = logging.getLogger(__name__)

# Shorter than this is a teaser, not something worth reading on the Kindle.
MIN_TEXT_CHARS = 200

# Reasons an entry didn't become an article.
SEEN_URL = "seen-url"  # delivered in an earlier issue
SEEN_CONTENT = "seen-content"  # same text delivered earlier under another URL
DUPLICATE = "duplicate"  # appears twice in today's feeds
NO_TEXT = "no-text"  # page unreachable and the feed summary is too short


@dataclass(frozen=True)
class Article:
    entry: Entry
    text: str
    content_hash: str
    full_text: bool  # False when the text is the feed summary because extraction failed


@dataclass
class CollectResult:
    articles: list[Article] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)


def strip_html(fragment: str) -> str:
    """Plain text from a feed summary, which is often an HTML snippet."""
    no_tags = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()


def extract_text(page: bytes | str, url: str) -> str | None:
    """Main text of a web page, without navigation, ads or comments."""
    text = trafilatura.extract(
        page,
        url=url,
        include_comments=False,
        include_tables=False,
        favor_precision=True,
    )
    return text.strip() if text else None


def _text_for(entry: Entry, get: Getter, min_chars: int) -> tuple[str, bool] | None:
    try:
        text = extract_text(get(entry.url), entry.url)
    except Exception as e:  # unreachable page: fall back to the summary
        log.info("fetch failed: %s: %s", entry.url, e)
        text = None
    if text and len(text) >= min_chars:
        return text, True
    summary = strip_html(entry.summary)
    if len(summary) >= min_chars:
        return summary, False
    return None


def collect(
    entries: Iterable[Entry],
    store: SeenStore,
    get: Getter = http_get,
    min_chars: int = MIN_TEXT_CHARS,
) -> CollectResult:
    """Fetch full text for new entries. Seen URLs are skipped before any download.

    Doesn't mark anything as seen: that happens once an article is actually
    delivered, so an article cut by today's caps can still make tomorrow's issue.
    """
    result = CollectResult()
    urls_today: set[str] = set()
    hashes_today: set[str] = set()
    for entry in entries:
        key = normalize_url(entry.url)
        if key in urls_today:
            result.skipped[DUPLICATE] += 1
            continue
        urls_today.add(key)
        if store.url_seen(entry.url):
            result.skipped[SEEN_URL] += 1
            continue
        found = _text_for(entry, get, min_chars)
        if found is None:
            result.skipped[NO_TEXT] += 1
            continue
        text, full = found
        digest = content_hash(text)
        if digest in hashes_today:
            result.skipped[DUPLICATE] += 1
            continue
        hashes_today.add(digest)
        if store.hash_seen(digest):
            result.skipped[SEEN_CONTENT] += 1
            continue
        result.articles.append(Article(entry, text, digest, full))
    return result


def mark_delivered(articles: Iterable[Article], store: SeenStore) -> None:
    for a in articles:
        store.mark_seen(a.entry.url, a.content_hash, a.entry.title, a.entry.category)
