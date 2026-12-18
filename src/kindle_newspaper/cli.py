"""Command-line entry point."""

import argparse
import logging
from collections import Counter
from pathlib import Path

from kindle_newspaper import __version__
from kindle_newspaper.config import DEFAULT_FEEDS_PATH, ConfigError, load_config
from kindle_newspaper.fetch import fetch_all


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kindle-newspaper",
        description="Build and deliver a calm daily digest to the Kindle.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    fetch = sub.add_parser("fetch", help="Fetch all feeds and print what came back")
    fetch.add_argument("--feeds", type=Path, default=DEFAULT_FEEDS_PATH, help="path to feeds.yaml")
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


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "fetch":
        return cmd_fetch(args.feeds)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
