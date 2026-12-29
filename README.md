# Kindle newspaper

A finite, calm daily digest delivered to the Kindle Scribe every morning, so the
morning starts on the Kindle instead of the phone.

Pipeline (built step by step): RSS feeds → full text → dedup → calm filter →
selection with caps → EPUB → Send-to-Kindle email.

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

## Calm filter

`collect` drops negative or upsetting articles before they can take a slot in the
issue. Rules live in `calm.yaml`:

- `strict`: always applied. Mass violence, assaults, killings, tragedies, animal
  cruelty.
- `soft`: used by the `keywords` backend (war, overdoses, famine...).

A rule matching the title drops the article. In the text, one passing mention is
not enough: it takes `text_hits` matches (2 strict, 3 soft). Phrases under `allow`
(like "kill switch") never count.

Every dropped article is logged once to `data/dropped.log` (time, rule, match,
category, title, URL), so you can see what was cut and tune the rules:

```sh
tail -n 30 data/dropped.log
uv run kindle-newspaper calm-check "Stray dogs poisoned in park"
# drop: strict:animal-cruelty (title: Stray dogs poisoned)
```

The backend is pluggable (`CALM_BACKEND`, default `keywords`). A local model or an
LLM API can be added later as another backend; strict rules still run first.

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
