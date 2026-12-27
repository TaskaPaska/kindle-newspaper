"""Command-line entry point."""

import argparse
import logging
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from kindle_newspaper import __version__
from kindle_newspaper.config import DEFAULT_FEEDS_PATH, ConfigError, load_config
from kindle_newspaper.extract import collect
from kindle_newspaper.fetch import fetch_all
from kindle_newspaper.selection import select
from kindle_newspaper.store import DEFAULT_DB_PATH, SeenStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kindle-newspaper",
        description="Build and deliver a calm daily digest to the Kindle.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    fetch = sub.add_parser("fetch", help="Fetch all feeds and print what came back")
    fetch.add_argument("--feeds", type=Path, default=DEFAULT_FEEDS_PATH, help="path to feeds.yaml")

    col = sub.add_parser(
        "collect",
        help="Fetch feeds, download full text, drop delivered articles, select today's issue",
    )
    col.add_argument("--feeds", type=Path, default=DEFAULT_FEEDS_PATH, help="path to feeds.yaml")
    col.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="path to the SQLite db")
    return parser


def cmd_fetch(feeds_path: Path) -> int:
    try:
        config = load_config(feeds_path)
    except ConfigError as e:
        print(e)
        return 2
    result = fetch_all(config)
    counts = Counter(e.category for e in result.entries)
    for cat in config.categories:
        print(f"{cat.id}: {counts.get(cat.id, 0)} entries")
    for err in result.errors:
        print(f"FAILED {err.category}/{err.source}: {err.error}")
    return 1 if result.errors and not result.entries else 0


def cmd_collect(feeds_path: Path, db_path: Path) -> int:
    try:
        config = load_config(feeds_path)
    except ConfigError as e:
        print(e)
        return 2
    fetched = fetch_all(config)
    with SeenStore(db_path) as store:
        result = collect(fetched.entries, store)
    issue = select(result.articles, config, datetime.now(UTC))
    counts = Counter(a.entry.category for a in result.articles)
    picked = Counter(a.entry.category for a in issue.articles)
    summary_only = sum(not a.full_text for a in result.articles)
    for cat in config.categories:
        print(f"{cat.id}: {counts.get(cat.id, 0)} new articles, {picked.get(cat.id, 0)} selected")
    print(f"issue closing {issue.cutoff:%Y-%m-%d %H:%M %Z}: {len(issue.articles)} articles")
    print(f"summary only (page not extracted): {summary_only}")
    for reason, n in sorted(result.skipped.items()):
        print(f"skipped {reason}: {n}")
    for reason, n in sorted(issue.dropped.items()):
        print(f"not selected {reason}: {n}")
    for err in fetched.errors:
        print(f"FAILED {err.category}/{err.source}: {err.error}")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "fetch":
        return cmd_fetch(args.feeds)
    if args.command == "collect":
        return cmd_collect(args.feeds, args.db)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
