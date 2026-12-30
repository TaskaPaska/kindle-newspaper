"""Write a day's articles as an issue folder and turn it into an EPUB with Calibre.

The issue folder holds `issue.json` (title, date, sections in order) and one small
HTML file per article. `recipes/kindle_newspaper.recipe` reads it in `parse_index()`,
so Calibre builds a proper periodical: sections, article list, Kindle navigation.
"""

import html
import json
import os
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from kindle_newspaper.config import FeedsConfig
from kindle_newspaper.extract import Article

RECIPE_PATH = Path(__file__).resolve().parents[2] / "recipes" / "kindle_newspaper.recipe"
ISSUE_ENV = "KINDLE_NEWSPAPER_ISSUE"  # the recipe reads the issue folder from here
ISSUE_FILE = "issue.json"
DEFAULT_TITLE = "Morning Paper"
# Calibre output profile tuned for the Scribe's screen size.
OUTPUT_PROFILE = "kindle_scribe"
DESCRIPTION_CHARS = 160
BUILD_TIMEOUT_SECONDS = 600


class BuildError(Exception):
    """ebook-convert is missing or failed."""


@dataclass(frozen=True)
class IssueInfo:
    path: Path
    sections: int
    articles: int


def _description(text: str, limit: int = DESCRIPTION_CHARS) -> str:
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    cut = flat[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",.;:") + "…"


def article_html(article: Article) -> str:
    """A standalone page for one article: headline, byline, paragraphs, source link."""
    e = article.entry
    byline = [e.source]
    if e.published:
        byline.append(e.published.strftime("%d %b %Y"))
    if not article.full_text:
        byline.append("summary only")
    paragraphs = "\n".join(
        f"<p>{html.escape(p.strip())}</p>" for p in article.text.split("\n") if p.strip()
    )
    url = html.escape(e.url, quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html><head><meta charset="utf-8">'
        f"<title>{html.escape(e.title)}</title></head>\n"
        "<body>\n"
        f"<h1>{html.escape(e.title)}</h1>\n"
        f'<p class="byline">{html.escape(" · ".join(byline))}</p>\n'
        f"{paragraphs}\n"
        f'<p class="source">Source: <a href="{url}">{html.escape(e.url)}</a></p>\n'
        "</body></html>\n"
    )


def write_issue(
    articles: Iterable[Article],
    config: FeedsConfig,
    out_dir: Path,
    issue_date: date,
    title: str = DEFAULT_TITLE,
) -> IssueInfo:
    """Write the issue folder. Sections follow the order of feeds.yaml, articles keep
    the order they were given in (the selection step decides it). Empty sections are
    left out. Articles from a category not in feeds.yaml go in a last "Other" section.
    """
    out_dir = Path(out_dir)
    art_dir = out_dir / "articles"
    if art_dir.exists():
        shutil.rmtree(art_dir)
    art_dir.mkdir(parents=True)

    names = {c.id: c.name for c in config.categories}
    by_cat: dict[str, list[Article]] = {}
    for a in articles:
        by_cat.setdefault(a.entry.category, []).append(a)
    order = [c.id for c in config.categories] + [c for c in by_cat if c not in names]

    sections = []
    n = 0
    for cat in order:
        if not by_cat.get(cat):
            continue
        items = []
        for a in by_cat[cat]:
            n += 1
            rel = f"articles/{n:03d}.html"
            (out_dir / rel).write_text(article_html(a), encoding="utf-8")
            items.append(
                {
                    "title": a.entry.title,
                    "file": rel,
                    "url": a.entry.url,
                    "source": a.entry.source,
                    "description": _description(a.text),
                }
            )
        sections.append({"title": names.get(cat, "Other"), "articles": items})

    issue = {"title": title, "date": issue_date.isoformat(), "sections": sections}
    path = out_dir / ISSUE_FILE
    path.write_text(json.dumps(issue, ensure_ascii=False, indent=2), encoding="utf-8")
    return IssueInfo(path=path, sections=len(sections), articles=n)


def build_command(output: Path, ebook_convert: str = "ebook-convert") -> list[str]:
    return [
        ebook_convert,
        str(RECIPE_PATH),
        str(output),
        "--output-profile",
        OUTPUT_PROFILE,
    ]


def build_epub(
    issue_dir: Path,
    output: Path,
    ebook_convert: str = "ebook-convert",
    run=subprocess.run,
) -> Path:
    """Run Calibre's ebook-convert on the recipe. Returns the EPUB path."""
    issue_dir = Path(issue_dir).resolve()
    if not (issue_dir / ISSUE_FILE).is_file():
        raise BuildError(f"{issue_dir}: no {ISSUE_FILE} (write the issue first)")
    if run is subprocess.run and shutil.which(ebook_convert) is None:
        raise BuildError(f"{ebook_convert} not found: install Calibre or use the Docker image")
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, ISSUE_ENV: str(issue_dir)}
    try:
        proc = run(
            build_command(output, ebook_convert),
            env=env,
            capture_output=True,
            text=True,
            timeout=BUILD_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as e:
        raise BuildError(f"ebook-convert timed out after {BUILD_TIMEOUT_SECONDS}s") from e
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout or "").strip().splitlines()[-15:])
        raise BuildError(f"ebook-convert failed (exit {proc.returncode}):\n{tail}")
    if not output.is_file():
        raise BuildError(f"ebook-convert finished but {output} is missing")
    return output
