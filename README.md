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

## Selection

`collect` also picks today's issue and prints how many articles each category got.

- Window: the issue closes at `cutoff` (05:00 Tbilisi time by default). Articles
  published after it wait for the next issue; articles older than `max_age_hours`
  are dropped. Articles without a date are kept.
- Caps: at most `cap` articles per category, `global_cap` per issue. When the issue
  is full, categories take turns so each keeps a share. `optional: true` categories
  only get what's left.
- Order: categories as listed in `feeds.yaml`. Inside a category the feeds take
  turns, each in its own order (Reddit top feeds are sorted by score).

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
