"""Calm filter: drop negative or upsetting articles before they reach the issue.

Two layers:

- strict rules (calm.yaml `strict`) always run and drop mass violence, assaults,
  killings, tragedies and animal cruelty, whatever the backend.
- a backend judges the rest. Today the only one is "keywords" (calm.yaml `soft`).
  A local model or an LLM API can be added as another `Classifier` later and picked
  with the CALM_BACKEND env var.

Every dropped title is appended to a log so the rules can be tuned.
"""

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from kindle_newspaper.config import ConfigError
from kindle_newspaper.extract import Article

DEFAULT_RULES_PATH = Path("calm.yaml")
DEFAULT_DROP_LOG = Path("data/dropped.log")
DEFAULT_BACKEND = "keywords"


class TextHits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strict: int = Field(default=2, ge=1)
    soft: int = Field(default=3, ge=1)


def _check_patterns(groups: dict[str, list[str]]) -> dict[str, list[str]]:
    for name, patterns in groups.items():
        for p in patterns:
            try:
                re.compile(p)
            except re.error as e:
                raise ValueError(f"{name}: bad pattern {p!r}: {e}") from e
    return groups


class CalmRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text_hits: TextHits = Field(default_factory=TextHits)
    allow: list[str] = Field(default_factory=list)
    strict: dict[str, list[str]]
    soft: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("strict", "soft")
    @classmethod
    def _valid_patterns(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        return _check_patterns(v)

    @field_validator("allow")
    @classmethod
    def _valid_allow(cls, v: list[str]) -> list[str]:
        _check_patterns({"allow": v})
        return v


def load_rules(path: Path = DEFAULT_RULES_PATH) -> CalmRules:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ConfigError(f"{path}: file not found") from e
    except yaml.YAMLError as e:
        raise ConfigError(f"{path}: invalid YAML: {e}") from e
    try:
        return CalmRules.model_validate(raw)
    except ValidationError as e:
        lines = [f"{path}: invalid calm rules"]
        for err in e.errors():
            loc = ".".join(str(p) for p in err["loc"]) or "(root)"
            lines.append(f"  {loc}: {err['msg']}")
        raise ConfigError("\n".join(lines)) from e


@dataclass(frozen=True)
class Verdict:
    keep: bool
    rule: str = ""  # e.g. "strict:killing" or "soft:war"
    match: str = ""  # the text that matched
    where: str = ""  # "title" or "text"


KEEP = Verdict(keep=True)


class Classifier(Protocol):
    """A backend that decides whether an article is calm enough."""

    name: str

    def classify(self, title: str, text: str) -> Verdict: ...


def _word(pattern: str) -> str:
    return rf"(?<!\w)(?:{pattern})(?!\w)"


class RuleSet:
    """Named groups of patterns: drop on a title match or on `text_hits` text matches."""

    def __init__(self, layer: str, groups: dict[str, list[str]], text_hits: int, allow: list[str]):
        self.text_hits = text_hits
        self._groups = [
            (f"{layer}:{name}", re.compile("|".join(_word(p) for p in patterns), re.IGNORECASE))
            for name, patterns in groups.items()
            if patterns
        ]
        self._allow = (
            re.compile("|".join(_word(p) for p in allow), re.IGNORECASE) if allow else None
        )

    def _clean(self, s: str) -> str:
        return self._allow.sub(" ", s) if self._allow else s

    def check(self, title: str, text: str) -> Verdict:
        title = self._clean(title)
        for rule, rx in self._groups:
            if m := rx.search(title):
                return Verdict(False, rule, m.group(0), "title")
        text = self._clean(text)
        best: tuple[int, str, str] | None = None
        for rule, rx in self._groups:
            found = [m.group(0) for m in rx.finditer(text)]
            if found and len(found) >= self.text_hits and (best is None or len(found) > best[0]):
                best = (len(found), rule, found[0])
        if best:
            n, rule, first = best
            return Verdict(False, rule, f"{first} (x{n})", "text")
        return KEEP


class KeywordClassifier:
    """Default backend: the `soft` lists in calm.yaml. Free and runs anywhere."""

    name = "keywords"

    def __init__(self, rules: CalmRules):
        self._rules = RuleSet("soft", rules.soft, rules.text_hits.soft, rules.allow)

    def classify(self, title: str, text: str) -> Verdict:
        return self._rules.check(title, text)


BACKENDS = {"keywords": KeywordClassifier}


class CalmFilter:
    """Strict rules first, then the backend."""

    def __init__(self, rules: CalmRules, backend: Classifier):
        self.backend = backend
        self._strict = RuleSet("strict", rules.strict, rules.text_hits.strict, rules.allow)

    def check(self, title: str, text: str) -> Verdict:
        verdict = self._strict.check(title, text)
        if not verdict.keep:
            return verdict
        return self.backend.classify(title, text)


def build_filter(rules: CalmRules, backend: str | None = None) -> CalmFilter:
    name = (backend or os.environ.get("CALM_BACKEND") or DEFAULT_BACKEND).strip().lower()
    if name not in BACKENDS:
        known = ", ".join(sorted(BACKENDS))
        raise ConfigError(f"unknown CALM_BACKEND {name!r} (available: {known})")
    return CalmFilter(rules, BACKENDS[name](rules))


@dataclass(frozen=True)
class Dropped:
    article: Article
    verdict: Verdict


@dataclass
class FilterResult:
    kept: list[Article] = field(default_factory=list)
    dropped: list[Dropped] = field(default_factory=list)


def filter_articles(articles: Iterable[Article], calm: CalmFilter) -> FilterResult:
    result = FilterResult()
    for a in articles:
        verdict = calm.check(a.entry.title, a.text)
        if verdict.keep:
            result.kept.append(a)
        else:
            result.dropped.append(Dropped(a, verdict))
    return result


def _logged_urls(path: Path) -> set[str]:
    if not path.exists():
        return set()
    urls = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) >= 6:
            urls.add(parts[-1])
    return urls


def log_dropped(dropped: Iterable[Dropped], path: Path = DEFAULT_DROP_LOG) -> int:
    """Append dropped articles as tab-separated lines; skip URLs already logged.

    Columns: time, rule, where:match, category, title, url. Returns lines written.
    """
    seen = _logged_urls(path)
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    lines = []
    for d in dropped:
        url = d.article.entry.url
        if url in seen:
            continue
        seen.add(url)
        v = d.verdict
        e = d.article.entry
        cols = [now, v.rule, f"{v.where}:{v.match}", e.category, e.title, url]
        lines.append("\t".join(c.replace("\t", " ").replace("\n", " ") for c in cols))
    if lines:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return len(lines)
