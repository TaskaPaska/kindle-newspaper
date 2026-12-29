"""Command-line entry point."""

import argparse
import logging
from collections import Counter
from pathlib import Path

from kindle_newspaper import __version__
from kindle_newspaper.calm import (
    DEFAULT_DROP_LOG,
    DEFAULT_RULES_PATH,
    build_filter,
    filter_articles,
    load_rules,
    log_dropped,
)
from kindle_newspaper.config import DEFAULT_FEEDS_PATH, ConfigError, load_config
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
    col.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH, help="path to calm.yaml")
    col.add_argument(
        "--drop-log", type=Path, default=DEFAULT_DROP_LOG, help="where dropped titles are logged"
    )

    chk = sub.add_parser("calm-check", help="Show whether the calm filter would drop a title")
    chk.add_argument("title", help="article title to test")
    chk.add_argument("--text", default="", help="article text to test (optional)")
    chk.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH, help="path to calm.yaml")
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


def cmd_collect(feeds_path: Path, db_path: Path, rules_path: Path, drop_log: Path) -> int:
    try:
        config = load_config(feeds_path)
        calm = build_filter(load_rules(rules_path))
    except ConfigError as e:
        print(e)
        return 2
    fetched = fetch_all(config)
    with SeenStore(db_path) as store:
        result = collect(fetched.entries, store)
    filtered = filter_articles(result.articles, calm)
    log_dropped(filtered.dropped, drop_log)
    counts = Counter(a.entry.category for a in filtered.kept)
    summary_only = sum(not a.full_text for a in filtered.kept)
    for cat in config.categories:
        print(f"{cat.id}: {counts.get(cat.id, 0)} new articles")
    print(f"summary only (page not extracted): {summary_only}")
    for reason, n in sorted(result.skipped.items()):
        print(f"skipped {reason}: {n}")
    print(f"calm filter ({calm.backend.name}) dropped: {len(filtered.dropped)} (see {drop_log})")
    for err in fetched.errors:
        print(f"FAILED {err.category}/{err.source}: {err.error}")
    return 0


def cmd_calm_check(title: str, text: str, rules_path: Path) -> int:
    try:
        calm = build_filter(load_rules(rules_path))
    except ConfigError as e:
        print(e)
        return 2
    v = calm.check(title, text)
    if v.keep:
        print(f"keep ({calm.backend.name})")
    else:
        print(f"drop: {v.rule} ({v.where}: {v.match})")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "fetch":
        return cmd_fetch(args.feeds)
    if args.command == "collect":
        return cmd_collect(args.feeds, args.db, args.rules, args.drop_log)
    if args.command == "calm-check":
        return cmd_calm_check(args.title, args.text, args.rules)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
