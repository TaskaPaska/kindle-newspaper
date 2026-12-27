from datetime import UTC, datetime, time, timedelta

import pytest

from kindle_newspaper.config import Category, FeedsConfig
from kindle_newspaper.extract import Article
from kindle_newspaper.fetch import Entry
from kindle_newspaper.selection import (
    CATEGORY_CAP,
    GLOBAL_CAP,
    TOO_NEW,
    TOO_OLD,
    UNKNOWN_CATEGORY,
    issue_cutoff,
    select,
)

# 05:00 in Tbilisi (UTC+4) is 01:00 UTC.
CUTOFF = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
NOW = CUTOFF + timedelta(hours=1)
FRESH = CUTOFF - timedelta(hours=3)

_counter = 0


def art(category: str, source: str = "feed", published: datetime | None = FRESH) -> Article:
    global _counter
    _counter += 1
    entry = Entry(
        title=f"{category}-{source}-{_counter}",
        url=f"https://news.example/{_counter}",
        category=category,
        source=source,
        published=published,
        summary="",
    )
    return Article(entry=entry, text="text", content_hash=str(_counter), full_text=True)


def config(global_cap: int = 20, **caps: int) -> FeedsConfig:
    cats = [Category(id=cid, name=cid, cap=cap) for cid, cap in caps.items()]
    return FeedsConfig(global_cap=global_cap, categories=cats)


def titles(articles: list[Article]) -> list[str]:
    return [a.entry.title for a in articles]


@pytest.mark.parametrize(
    ("now_utc", "expected_utc"),
    [
        (datetime(2026, 12, 28, 2, 0, tzinfo=UTC), datetime(2026, 12, 28, 1, 0, tzinfo=UTC)),
        (datetime(2026, 12, 28, 1, 0, tzinfo=UTC), datetime(2026, 12, 28, 1, 0, tzinfo=UTC)),
        # 04:59 local is before today's cutoff: yesterday's issue is still current.
        (datetime(2026, 12, 28, 0, 59, tzinfo=UTC), datetime(2026, 12, 27, 1, 0, tzinfo=UTC)),
    ],
)
def test_issue_cutoff(now_utc, expected_utc):
    cutoff = issue_cutoff(now_utc, config(tech=1))
    assert cutoff == expected_utc
    assert cutoff.tzinfo is not None and cutoff.hour == 5


def test_custom_cutoff_and_timezone():
    cfg = FeedsConfig(global_cap=5, cutoff=time(6, 30), timezone="UTC", categories=[])
    assert issue_cutoff(NOW, cfg) == datetime(2026, 12, 27, 6, 30, tzinfo=UTC)


def test_window_drops_too_new_and_too_old_keeps_undated():
    new = art("tech", published=CUTOFF + timedelta(minutes=1))
    old = art("tech", published=CUTOFF - timedelta(hours=49))
    edge = art("tech", published=CUTOFF - timedelta(hours=48))
    undated = art("tech", published=None)
    result = select([new, old, edge, undated], config(tech=5), NOW)
    assert result.articles == [edge, undated]
    assert result.dropped == {TOO_NEW: 1, TOO_OLD: 1}
    assert result.cutoff == CUTOFF


def test_category_cap_keeps_first_in_feed_order():
    items = [art("tech") for _ in range(5)]
    result = select(items, config(tech=3), NOW)
    assert result.articles == items[:3]
    assert result.dropped == {CATEGORY_CAP: 2}


def test_feeds_take_turns_inside_a_category():
    a1, a2, a3 = art("tech", "a"), art("tech", "a"), art("tech", "a")
    b1 = art("tech", "b")
    result = select([a1, a2, a3, b1], config(tech=3), NOW)
    assert result.articles == [a1, b1, a2]


def test_order_follows_feeds_yaml_categories():
    econ, tech = art("econ"), art("tech")
    result = select([econ, tech], config(tech=2, econ=2), NOW)
    assert result.articles == [tech, econ]


def test_global_cap_shares_slots_fairly():
    items = [art("tech") for _ in range(4)] + [art("econ") for _ in range(4)] + [art("games")]
    result = select(items, config(global_cap=5, tech=4, econ=4, games=4), NOW)
    assert [a.entry.category for a in result.articles] == ["tech", "tech", "econ", "econ", "games"]
    assert result.dropped == {GLOBAL_CAP: 4}


def test_optional_categories_only_get_leftover_slots():
    cfg = FeedsConfig(
        global_cap=3,
        categories=[
            Category(id="fashion", name="Fashion", cap=2, optional=True),
            Category(id="tech", name="Tech", cap=2),
            Category(id="econ", name="Econ", cap=2),
        ],
    )
    items = [art("fashion"), art("fashion"), art("tech"), art("tech"), art("econ")]
    result = select(items, cfg, NOW)
    assert [a.entry.category for a in result.articles] == ["tech", "tech", "econ"]
    assert result.dropped == {GLOBAL_CAP: 2}

    roomy = select(items, cfg.model_copy(update={"global_cap": 4}), NOW)
    assert [a.entry.category for a in roomy.articles] == ["fashion", "tech", "tech", "econ"]


def test_zero_cap_and_unknown_category():
    result = select([art("tech"), art("gone")], config(tech=0), NOW)
    assert result.articles == []
    assert result.dropped == {CATEGORY_CAP: 1, UNKNOWN_CATEGORY: 1}


def test_empty_input():
    result = select([], config(tech=3), NOW)
    assert result.articles == [] and not result.dropped
