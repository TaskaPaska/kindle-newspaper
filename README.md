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
