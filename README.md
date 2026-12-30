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

## EPUB

The issue is built as a Calibre periodical (sections, article list, Kindle
periodical navigation) with the `kindle_scribe` output profile.

1. `write_issue()` (in `epub.py`) writes an issue folder: `issue.json` (title, date,
   sections in `feeds.yaml` order) and one HTML file per article.
2. `recipes/kindle_newspaper.recipe` reads that folder in `parse_index()`. It
   downloads nothing.
3. Calibre's `ebook-convert` turns it into the EPUB:

```sh
uv run kindle-newspaper build-epub tests/fixtures/sample_issue -o out/sample.epub
```

That needs Calibre (`ebook-convert`) installed. Or use the Docker image, which has it:

```sh
docker build -t kindle-newspaper .
docker run --rm -v "$PWD/tests/fixtures/sample_issue:/issue:ro" -v "$PWD/out:/out" \
  kindle-newspaper build-epub /issue -o /out/sample.epub
```

`tests/fixtures/sample_issue` is a small made-up issue for checking the layout on
the Kindle.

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
