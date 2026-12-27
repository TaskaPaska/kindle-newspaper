"""Fetch RSS/Atom feeds and turn them into plain entries."""

import calendar
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit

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
    # Where people discuss it, when that isn't the article itself (a Reddit thread).
    discussion_url: str | None = None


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


# Reddit hosts that serve images, videos or galleries, not articles to extract.
_REDDIT_MEDIA_HOSTS = {"i.redd.it", "v.redd.it", "preview.redd.it", "i.reddituploads.com"}


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _is_reddit(url: str) -> bool:
    host = _host(url)
    return host in ("reddit.com", "redd.it") or host.endswith((".reddit.com", ".redd.it"))


class _LinkFinder(HTMLParser):
    """Finds the href of the first <a> whose text is "[link]"."""

    def __init__(self) -> None:
        super().__init__()
        self.href: str | None = None
        self._current: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a" and self.href is None:
            self._current = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._current is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current is not None:
            if "".join(self._text).strip() == "[link]":
                self.href = self._current.strip()
            self._current = None


def reddit_article_url(thread_url: str, content_html: str) -> str | None:
    """The article a Reddit link post points to, or None to keep the thread URL.

    Reddit feed entries link to the comment thread. Link posts carry the real
    article in an "[link]" anchor; for self-posts that anchor points back to the
    thread. Images, videos and galleries hosted on Reddit have no article either.
    """
    if not _is_reddit(thread_url):
        return None
    finder = _LinkFinder()
    finder.feed(content_html)
    href = finder.href
    if not href or not href.startswith(("http://", "https://")):
        return None
    if _host(href) in _REDDIT_MEDIA_HOSTS or _is_reddit(href):
        return None
    return href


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
        summary = (item.get("summary") or "").strip()
        discussion_url = None
        article_url = reddit_article_url(url, summary)
        if article_url:
            url, discussion_url = article_url, url
        entries.append(
            Entry(
                title=title,
                url=url,
                category=category.id,
                source=feed.name,
                published=_published(item),
                summary=summary,
                discussion_url=discussion_url,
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
