"""Pick today's articles: cutoff window, per-category and global caps, ordering.

Order in the issue follows feeds.yaml: categories in their listed order, and
inside a category the feeds take turns, each keeping its own order (Reddit's
top-of-day feeds are already sorted by score).

When the issue is over global_cap, every category keeps a fair share: slots are
handed out one at a time across categories, required ones first, optional ones
(optional: true) only with what's left.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from kindle_newspaper.config import FeedsConfig
from kindle_newspaper.extract import Article

# Reasons an article didn't make the issue.
TOO_NEW = "after-cutoff"  # published after the cutoff: goes in the next issue
TOO_OLD = "too-old"  # published more than max_age_hours before the cutoff
UNKNOWN_CATEGORY = "unknown-category"  # category no longer in feeds.yaml
CATEGORY_CAP = "category-cap"
GLOBAL_CAP = "global-cap"


@dataclass
class Selection:
    cutoff: datetime
    articles: list[Article] = field(default_factory=list)
    dropped: Counter[str] = field(default_factory=Counter)


def issue_cutoff(now: datetime, config: FeedsConfig) -> datetime:
    """The latest cutoff at or before now, in the configured timezone."""
    local = now.astimezone(config.tz)
    cutoff = local.replace(
        hour=config.cutoff.hour, minute=config.cutoff.minute, second=0, microsecond=0
    )
    if cutoff > local:
        cutoff -= timedelta(days=1)
    return cutoff


def _interleave_sources(articles: list[Article]) -> list[Article]:
    """Feeds take turns, so one busy feed can't fill a whole category."""
    by_source: dict[str, list[Article]] = {}
    for a in articles:
        by_source.setdefault(a.entry.source, []).append(a)
    queues = list(by_source.values())
    out: list[Article] = []
    for i in range(max((len(q) for q in queues), default=0)):
        out.extend(q[i] for q in queues if i < len(q))
    return out


def _share_slots(lengths: list[int], slots: int) -> list[int]:
    """Hand out slots one at a time across categories until slots or articles run out."""
    taken = [0] * len(lengths)
    while slots > 0:
        progressed = False
        for i, n in enumerate(lengths):
            if slots > 0 and taken[i] < n:
                taken[i] += 1
                slots -= 1
                progressed = True
        if not progressed:
            break
    return taken


def select(articles: Iterable[Article], config: FeedsConfig, now: datetime) -> Selection:
    cutoff = issue_cutoff(now, config)
    oldest = cutoff - timedelta(hours=config.max_age_hours)
    result = Selection(cutoff=cutoff)

    per_category: dict[str, list[Article]] = {c.id: [] for c in config.categories}
    for a in articles:
        published = a.entry.published
        if published is not None and published > cutoff:
            result.dropped[TOO_NEW] += 1
        elif published is not None and published < oldest:
            result.dropped[TOO_OLD] += 1
        elif a.entry.category not in per_category:
            result.dropped[UNKNOWN_CATEGORY] += 1
        else:
            per_category[a.entry.category].append(a)

    capped: dict[str, list[Article]] = {}
    for cat in config.categories:
        ordered = _interleave_sources(per_category[cat.id])
        capped[cat.id] = ordered[: cat.cap]
        result.dropped[CATEGORY_CAP] += len(ordered) - len(capped[cat.id])

    required = [c.id for c in config.categories if not c.optional]
    optional = [c.id for c in config.categories if c.optional]
    keep: dict[str, int] = {}
    slots = config.global_cap
    for group in (required, optional):
        taken = _share_slots([len(capped[c]) for c in group], slots)
        keep.update(zip(group, taken, strict=True))
        slots -= sum(taken)

    for cat in config.categories:
        chosen = capped[cat.id][: keep[cat.id]]
        result.articles.extend(chosen)
        result.dropped[GLOBAL_CAP] += len(capped[cat.id]) - len(chosen)

    result.dropped = +result.dropped  # drop zero counts
    return result
