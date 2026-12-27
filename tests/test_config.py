from pathlib import Path

import pytest

from kindle_newspaper.config import ConfigError, load_config

REPO_ROOT = Path(__file__).resolve().parents[1]

VALID = """
global_cap: 10
categories:
  - id: tech
    name: Technology
    cap: 3
    feeds:
      - name: Example
        url: https://example.com/feed.xml
"""


def write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "feeds.yaml"
    p.write_text(text)
    return p


def test_repo_feeds_yaml_is_valid():
    config = load_config(REPO_ROOT / "feeds.yaml")
    assert config.global_cap > 0
    assert {c.id for c in config.categories} >= {"software-dev", "technology", "economics"}


def test_loads_valid_config(tmp_path):
    config = load_config(write(tmp_path, VALID))
    assert config.global_cap == 10
    cat = config.categories[0]
    assert (cat.id, cat.cap, cat.optional) == ("tech", 3, False)
    assert cat.feeds[0].url == "https://example.com/feed.xml"


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_invalid_yaml(tmp_path):
    with pytest.raises(ConfigError, match="invalid YAML"):
        load_config(write(tmp_path, "global_cap: [1,"))


@pytest.mark.parametrize(
    ("bad", "where"),
    [
        (VALID.replace("cap: 3", "cap: -1"), "categories.0.cap"),
        (VALID.replace("https://example.com", "ftp://example.com"), "categories.0.feeds.0.url"),
        (VALID.replace("id: tech", "id: Tech News"), "categories.0.id"),
        (VALID.replace("global_cap: 10", "global_cap: 0"), "global_cap"),
        (VALID + "extra: 1\n", "extra"),
    ],
)
def test_schema_errors_name_the_field(tmp_path, bad, where):
    with pytest.raises(ConfigError) as exc:
        load_config(write(tmp_path, bad))
    assert where in str(exc.value)


def test_duplicate_category_ids(tmp_path):
    text = VALID + "  - id: tech\n    name: Again\n    cap: 1\n"
    with pytest.raises(ConfigError, match="duplicate category id: tech"):
        load_config(write(tmp_path, text))


def test_cutoff_defaults(tmp_path):
    config = load_config(write(tmp_path, VALID))
    assert config.cutoff.hour == 5 and config.cutoff.minute == 0
    assert config.timezone == "Asia/Tbilisi"
    assert config.max_age_hours == 48


def test_cutoff_settings(tmp_path):
    text = VALID + 'cutoff: "06:15"\ntimezone: Europe/Berlin\nmax_age_hours: 24\n'
    config = load_config(write(tmp_path, text))
    assert (config.cutoff.hour, config.cutoff.minute) == (6, 15)
    assert config.tz.key == "Europe/Berlin"
    assert config.max_age_hours == 24


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("timezone: Mars/Olympus\n", "unknown timezone"),
        ('cutoff: "25:00"\n', "cutoff"),
        ("max_age_hours: 0\n", "max_age_hours"),
    ],
)
def test_bad_cutoff_settings(tmp_path, extra, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, VALID + extra))
