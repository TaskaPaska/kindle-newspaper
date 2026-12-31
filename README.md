# Kindle newspaper

A finite, calm daily digest delivered to the Kindle Scribe every morning, so the
morning starts on the Kindle instead of the phone.

Pipeline (built step by step): RSS feeds → full text → dedup → selection with caps
→ calm filter → EPUB → Send-to-Kindle email.

## Run locally

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```sh
uv sync
uv run kindle-newspaper --help
```

## Feeds

`feeds.yaml` lists categories, their feeds and article caps (`cap` per category,
`global_cap` per issue). To check that every feed responds:

```sh
uv run kindle-newspaper fetch
```

It prints how many entries each category got and any feed that failed. A broken
feed never stops the others.

## Full text and dedup

```sh
uv run kindle-newspaper collect
```

Fetches the feeds, downloads each new article page and keeps only the main text
(trafilatura, no menus, ads or comments). If a page can't be read, the feed summary
is used when it's long enough. Prints new articles per category and what was skipped.

`data/kindle.db` (SQLite) remembers delivered articles by normalized URL and by a
hash of the text, so the same story never shows up twice, even under another URL.
`collect` only reads it: articles are marked as delivered once an issue is sent.

## Send to the Kindle

```sh
set -a; . ./.env; set +a        # load settings into the shell
uv run kindle-newspaper send out/paper.epub --dry-run
uv run kindle-newspaper send out/paper.epub
```

Emails the EPUB to your Send-to-Kindle address over SMTP (STARTTLS on 587 or
SSL on 465). Settings come from env vars, see `.env.example`. One-time setup in
Amazon (Manage Your Content and Devices > Preferences > Personal Document
Settings): note the Kindle's email and add the sender address to the approved
list, or Amazon rejects the mail.

`--dry-run` connects to nothing: it checks the file (must be an `.epub` under
50 MB) and prints who it would send to, or which env vars are missing. It never
prints the password. Exit code 1 means not ready.

## Checks

```sh
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

CI runs the same checks on every push and pull request.

## Config

Secrets come from env vars. Copy `.env.example` to `.env` and fill it in. Never
commit `.env`.
