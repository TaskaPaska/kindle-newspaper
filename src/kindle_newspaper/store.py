"""SQLite record of articles already delivered, so no issue repeats one.

An article counts as seen if its normalized URL or its content hash is in the
database. The hash catches the same story posted under different URLs.
"""

import hashlib
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DEFAULT_DB_PATH = Path("data/kindle.db")

# Query parameters that only track where a click came from.
_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src", "igshid", "si"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS seen (
    url_key      TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    title        TEXT NOT NULL,
    category     TEXT NOT NULL,
    seen_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS seen_content_hash ON seen (content_hash);
"""


def normalize_url(url: str) -> str:
    """Key for dedup: lowercase host without www, no fragment, tracking or trailing slash."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    if parts.port and parts.port not in (80, 443):
        host = f"{host}:{parts.port}"
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))


def content_hash(text: str) -> str:
    """Hash of the text ignoring case, punctuation and whitespace."""
    words = re.findall(r"\w+", text.lower())
    return hashlib.sha256(" ".join(words).encode("utf-8")).hexdigest()


class SeenStore:
    def __init__(self, path: Path | str = DEFAULT_DB_PATH) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "SeenStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def url_seen(self, url: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM seen WHERE url_key = ?", (normalize_url(url),)
        ).fetchone()
        return row is not None

    def hash_seen(self, digest: str) -> bool:
        row = self._db.execute("SELECT 1 FROM seen WHERE content_hash = ?", (digest,)).fetchone()
        return row is not None

    def mark_seen(
        self, url: str, digest: str, title: str, category: str, when: datetime | None = None
    ) -> None:
        when = when or datetime.now(UTC)
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO seen (url_key, content_hash, title, category, seen_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (normalize_url(url), digest, title, category, when.isoformat()),
            )

    def count(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM seen").fetchone()[0]
