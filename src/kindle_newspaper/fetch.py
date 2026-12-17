"""Fetch RSS/Atom feeds and turn them into plain entries."""

import calendar
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import feedparser
import httpx

from kindle_newspaper import __version__
from kindle_newspaper.config import Category, Feed, FeedsConfig

log = logging.getLogger(__name__)

# Reddit and some hosts reject requests without a descriptive User-Agent.
USER_AGENT = f"kindle-newspaper/{__version__} (personal RSS reader)"
TIMEOUT_SECONDS = 20.0

Getter = Callable[[str], bytes]


@dataclass(frozen=True)
class Entry:
    title: str
    url: str
    category: str
    source: str
    published: datetime | None
    summary: str


@dataclass(frozen=True)
class FeedError:
    category: str
    source: str
    url: str
    error: str


@dataclass(frozen=True)
class FetchResult:
    entries: list[Entry]
    errors: list[FeedError]


def http_get(url: str) -> bytes:
    resp = httpx.get(
        url,
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
        follow_redirects=True,
    )
    resp.raise_for_status()
    return resp.content


def _published(item: feedparser.FeedParserDict) -> datetime | None:
    parsed = item.get("published_parsed") or item.get("updated_parsed")
    if not parsed:
        return None
    return datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC)


def parse_feed(content: bytes, feed: Feed, category: Category) -> list[Entry]:
    """Parse feed bytes. Raises ValueError if the content isn't a usable feed."""
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"not a valid feed: {parsed.get('bozo_exception')}")
    entries = []
    for item in parsed.entries:
        url = item.get("link")
        title = (item.get("title") or "").strip()
        if not url or not title:
            continue
        entries.append(
            Entry(
                title=title,
                url=url,
                category=category.id,
                source=feed.name,
                published=_published(item),
                summary=(item.get("summary") or "").strip(),
            )
        )
    return entries


def fetch_all(config: FeedsConfig, get: Getter = http_get) -> FetchResult:
    """Fetch every feed. One broken feed never stops the others."""
    entries: list[Entry] = []
    errors: list[FeedError] = []
    for category in config.categories:
        for feed in category.feeds:
            try:
                entries.extend(parse_feed(get(feed.url), feed, category))
            except Exception as e:  # any feed failure is logged and skipped
                log.warning("feed failed: %s (%s): %s", feed.name, feed.url, e)
                errors.append(FeedError(category.id, feed.name, feed.url, str(e)))
    return FetchResult(entries=entries, errors=errors)
