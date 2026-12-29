from pathlib import Path

import pytest

from kindle_newspaper.calm import (
    BACKENDS,
    CalmFilter,
    CalmRules,
    Verdict,
    build_filter,
    filter_articles,
    load_rules,
    log_dropped,
)
from kindle_newspaper.config import ConfigError
from kindle_newspaper.extract import Article
from kindle_newspaper.fetch import Entry

RULES_PATH = Path(__file__).parent.parent / "calm.yaml"
CALM_TEXT = "The new release improves startup time and adds a better query planner. " * 5


@pytest.fixture(scope="module")
def calm() -> CalmFilter:
    return build_filter(load_rules(RULES_PATH), "keywords")


def article(title: str, text: str = CALM_TEXT, url: str = "", category: str = "tech") -> Article:
    entry = Entry(
        title=title,
        url=url or f"https://example.com/{abs(hash(title))}",
        category=category,
        source="test",
        published=None,
        summary="",
    )
    return Article(entry, text, "h", True)


def test_shipped_rules_load():
    rules = load_rules(RULES_PATH)
    for group in ("mass-violence", "assault", "killing", "tragedy", "animal-cruelty"):
        assert rules.strict[group], group


@pytest.mark.parametrize(
    ("title", "rule"),
    [
        ("Mass shooting at shopping mall leaves dozens hurt", "strict:mass-violence"),
        ("Death toll rises after blast", "strict:mass-violence"),
        ("Man arrested after woman sexually assaulted on train", "strict:assault"),
        ("Teen stabbed outside nightclub", "strict:assault"),
        ("Police investigate murder in city centre", "strict:killing"),
        ("Three people killed in overnight attack", "strict:killing"),
        ("Two officers were shot during traffic stop", "strict:killing"),
        ("Family mourns after tragic accident", "strict:tragedy"),
        ("Child drowned in river", "strict:tragedy"),
        ("Plane crash in the mountains", "strict:tragedy"),
        ("Stray dogs poisoned in Tbilisi park", "strict:animal-cruelty"),
        ("Outrage after dog killings in the capital", "strict:animal-cruelty"),
        ("Animal cruelty case goes to court", "strict:animal-cruelty"),
        ("Airstrikes hit the border region", "soft:war"),
        ("Hostages released after talks", "soft:war"),
        ("Ukraine war: talks resume in Geneva", "soft:war"),
    ],
)
def test_drops_upsetting_titles(calm, title, rule):
    v = calm.check(title, CALM_TEXT)
    assert not v.keep
    assert v.rule == rule
    assert v.where == "title"


@pytest.mark.parametrize(
    "title",
    [
        "PostgreSQL 18 makes vacuum faster",
        "Google added a kill switch to Chrome extensions",
        "This killer feature makes Neovim worth it",
        "Linux kernel: the OOM killer explained",
        "Murder mystery games to play this winter",
        "The process was killed by the OOM killer",
        "Grape harvest prices up 10% in Kakheti",
        "Star Wars Outlaws review",
        "Price war between airlines lowers fares",
        "Browser wars are back",
        "A new deadlift record at the regional meet",
        "Why my startup died: lessons from three years",
    ],
)
def test_keeps_calm_titles(calm, title):
    assert calm.check(title, CALM_TEXT).keep


def test_one_passing_mention_in_text_is_kept(calm):
    text = CALM_TEXT + " The author once wrote a novel about a murder. " + CALM_TEXT
    assert calm.check("A calm database story", text).keep


def test_repeated_strict_terms_in_text_drop(calm):
    text = CALM_TEXT + " The murder suspect was arrested. The murder happened at night. "
    v = calm.check("Local news roundup", text)
    assert not v.keep
    assert v.rule == "strict:killing"
    assert v.where == "text"
    assert "x2" in v.match


def test_soft_terms_need_more_text_hits(calm):
    two = CALM_TEXT + " casualties " * 2
    three = CALM_TEXT + " casualties " * 3
    assert calm.check("Weekly roundup", two).keep
    assert calm.check("Weekly roundup", three).rule == "soft:war"


def test_strict_rules_run_whatever_the_backend():
    class KeepAll:
        name = "keep-all"

        def classify(self, title: str, text: str) -> Verdict:
            return Verdict(keep=True)

    calm = CalmFilter(load_rules(RULES_PATH), KeepAll())
    assert not calm.check("Massacre in the village", "").keep
    assert calm.check("Airstrikes hit the border region", "").keep  # soft is the backend's job


def test_backend_from_env(monkeypatch):
    rules = load_rules(RULES_PATH)
    monkeypatch.setenv("CALM_BACKEND", "keywords")
    assert build_filter(rules).backend.name == "keywords"
    monkeypatch.setenv("CALM_BACKEND", "ollama")
    with pytest.raises(ConfigError, match="unknown CALM_BACKEND 'ollama'"):
        build_filter(rules)
    assert "keywords" in BACKENDS


def test_bad_pattern_is_a_config_error(tmp_path):
    p = tmp_path / "calm.yaml"
    p.write_text("strict:\n  bad: ['(unclosed']\n")
    with pytest.raises(ConfigError, match="bad pattern"):
        load_rules(p)


def test_missing_rules_file(tmp_path):
    with pytest.raises(ConfigError, match="file not found"):
        load_rules(tmp_path / "nope.yaml")


def test_rules_need_strict_section():
    with pytest.raises(ValueError):
        CalmRules.model_validate({"soft": {}})


def test_filter_and_log(calm, tmp_path):
    arts = [
        article("Rust 2026 edition is out"),
        article("Gunman opens fire in school", url="https://news.example/a"),
        article("Dogs poisoned in park", url="https://news.example/b", category="georgia"),
    ]
    result = filter_articles(arts, calm)
    assert [a.entry.title for a in result.kept] == ["Rust 2026 edition is out"]
    assert len(result.dropped) == 2

    log = tmp_path / "data" / "dropped.log"
    assert log_dropped(result.dropped, log) == 2
    lines = log.read_text().splitlines()
    assert len(lines) == 2
    cols = lines[1].split("\t")
    assert cols[1:] == [
        "strict:animal-cruelty",
        "title:Dogs poisoned",
        "georgia",
        "Dogs poisoned in park",
        "https://news.example/b",
    ]
    # Tomorrow the same articles come back: they aren't logged twice.
    assert log_dropped(result.dropped, log) == 0
    assert len(log.read_text().splitlines()) == 2


def test_nothing_dropped_writes_nothing(tmp_path):
    log = tmp_path / "data" / "dropped.log"
    assert log_dropped([], log) == 0
    assert not log.parent.exists()
