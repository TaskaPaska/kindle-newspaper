"""Command-line entry point."""

import argparse
import logging
from collections import Counter
from pathlib import Path

from kindle_newspaper import __version__
from kindle_newspaper.config import DEFAULT_FEEDS_PATH, ConfigError, load_config
from kindle_newspaper.epub import BuildError, build_epub
from kindle_newspaper.extract import collect
from kindle_newspaper.fetch import fetch_all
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
        help="Fetch feeds, download full text, drop already delivered articles, print counts",
    )
    col.add_argument("--feeds", type=Path, default=DEFAULT_FEEDS_PATH, help="path to feeds.yaml")
    col.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="path to the SQLite db")

    epub = sub.add_parser("build-epub", help="Turn an issue folder into an EPUB with Calibre")
    epub.add_argument("issue", type=Path, help="issue folder (with issue.json)")
    epub.add_argument(
        "-o", "--output", type=Path, default=Path("out/paper.epub"), help="EPUB to write"
    )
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
    counts = Counter(a.entry.category for a in result.articles)
    summary_only = sum(not a.full_text for a in result.articles)
    for cat in config.categories:
        print(f"{cat.id}: {counts.get(cat.id, 0)} new articles")
    print(f"summary only (page not extracted): {summary_only}")
    for reason, n in sorted(result.skipped.items()):
        print(f"skipped {reason}: {n}")
    for err in fetched.errors:
        print(f"FAILED {err.category}/{err.source}: {err.error}")
    return 0


def cmd_build_epub(issue_dir: Path, output: Path) -> int:
    try:
        path = build_epub(issue_dir, output)
    except BuildError as e:
        print(e)
        return 1
    print(f"wrote {path} ({path.stat().st_size // 1024} KB)")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "fetch":
        return cmd_fetch(args.feeds)
    if args.command == "collect":
        return cmd_collect(args.feeds, args.db)
    if args.command == "build-epub":
        return cmd_build_epub(args.issue, args.output)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
