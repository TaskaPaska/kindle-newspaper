"""Command-line entry point."""

import argparse
import logging
from collections import Counter
from pathlib import Path

from kindle_newspaper import __version__
from kindle_newspaper.config import DEFAULT_FEEDS_PATH, ConfigError, load_config
from kindle_newspaper.deliver import DeliveryError, SmtpSettings, dry_run_report, send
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

    snd = sub.add_parser("send", help="Email an EPUB to the Kindle (settings from env vars)")
    snd.add_argument("epub", type=Path, help="EPUB file to send")
    snd.add_argument("--subject", help="email subject (default: Kindle newspaper <date>)")
    snd.add_argument(
        "--dry-run", action="store_true", help="check file and settings, don't send anything"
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


def cmd_send(epub: Path, subject: str | None, dry_run: bool) -> int:
    try:
        if dry_run:
            lines, ready = dry_run_report(epub, subject=subject)
            print("\n".join(lines))
            return 0 if ready else 1
        settings = SmtpSettings.from_env()
        send(epub, settings, subject=subject)
    except DeliveryError as e:
        print(f"FAILED: {e}")
        return 1
    print(f"sent {epub.name} to {settings.kindle_email}")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "fetch":
        return cmd_fetch(args.feeds)
    if args.command == "collect":
        return cmd_collect(args.feeds, args.db)
    if args.command == "send":
        return cmd_send(args.epub, args.subject, args.dry_run)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
