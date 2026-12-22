"""Pick dinners for a week from saved recipes.

Rules:
- optional tag rules (see rules.py) are met when possible; misses are reported, never fatal
- never the same recipe twice in one plan
- recipes made or planned recently are only used once fresh ones run out
- higher-rated recipes are slightly more likely (unrated counts as 3 stars)
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from mealbot.planner.rules import Miss, Rule


@dataclass(frozen=True)
class Candidate:
    id: str
    slug: str
    name: str
    servings: float  # recipe's own yield; 0 if unknown
    rating: float | None = None
    recent: bool = False
    tags: frozenset[str] = field(default_factory=frozenset)  # lower-case tag names and slugs

    @property
    def weight(self) -> float:
        stars = self.rating if self.rating else 3.0
        return 0.5 + stars / 5  # 1★ = 0.7 ... 5★ = 1.5


def scale_for(candidate_servings: float, target_servings: int) -> float:
    """How much to scale a recipe to feed `target_servings`. Unknown yield -> 1x."""
    if candidate_servings and candidate_servings > 0:
        return round(target_servings / candidate_servings, 3)
    return 1.0


def pick_one(
    candidates: list[Candidate], exclude: set[str], rng: random.Random | None = None
) -> Candidate | None:
    rng = rng or random.Random()
    pool = [c for c in candidates if c.id not in exclude]
    if not pool:
        return None
    fresh = [c for c in pool if not c.recent]
    pool = fresh or pool
    return rng.choices(pool, weights=[c.weight for c in pool], k=1)[0]


def pick_week(
    candidates: list[Candidate], n: int, rng: random.Random | None = None
) -> list[Candidate | None]:
    """n picks without repeats. Entries are None once recipes run out."""
    rng = rng or random.Random()
    chosen: list[Candidate | None] = []
    used: set[str] = set()
    for _ in range(n):
        pick = pick_one(candidates, used, rng)
        if pick:
            used.add(pick.id)
        chosen.append(pick)
    return chosen


# ---- tag rules ----------------------------------------------------------------------------

ATTEMPTS = 60


def find_misses(picks: dict[int, Candidate | None], rules: list[Rule], candidates: list[Candidate]) -> list[Miss]:
    """Which rules the picks (day index -> recipe) don't satisfy. Rules that touch no planned day are skipped."""
    misses = []
    for rule in rules:
        applicable = [d for d in picks if d in rule.days]
        if not applicable:
            continue
        count = sum(1 for d in applicable if picks[d] and rule.tag in picks[d].tags)
        if count < rule.min or (rule.max is not None and count > rule.max):
            available = sum(1 for c in candidates if rule.tag in c.tags)
            misses.append(Miss(rule, count, len(applicable), available))
    return misses


def _cost(picks: dict[int, Candidate | None], rules: list[Rule], candidates: list[Candidate]) -> int:
    return sum(m.shortfall for m in find_misses(picks, rules, candidates))


def _weighted(pool: list[Candidate], rng: random.Random) -> Candidate:
    fresh = [c for c in pool if not c.recent]
    pool = fresh or pool
    return rng.choices(pool, weights=[c.weight for c in pool], k=1)[0]


def pick_for_day(
    candidates: list[Candidate],
    picks: dict[int, Candidate | None],
    day: int,
    rules: list[Rule],
    rng: random.Random,
) -> Candidate | None:
    """Choose a recipe for `day` given the other days' picks: no repeats, and among the recipes that
    leave the fewest rules missed, the usual fresh-first, rating-weighted choice."""
    used = {c.id for d, c in picks.items() if c and d != day}
    pool = [c for c in candidates if c.id not in used]
    if not pool:
        return None
    if rules:
        scored = [(_cost({**picks, day: c}, rules, candidates), c) for c in pool]
        best = min(s for s, _ in scored)
        pool = [c for s, c in scored if s == best]
    return _weighted(pool, rng)


def _order(days: list[int], rules: list[Rule]) -> list[int]:
    """Fill the days that rules care most about first (fewest eligible days = least flexible)."""
    def tightness(day: int) -> int:
        return sum(1 for r in rules if day in r.days and (r.min or r.max is not None))
    return sorted(days, key=lambda d: -tightness(d))


def pick_week_with_rules(
    candidates: list[Candidate], days: list[int], rules: list[Rule], rng: random.Random | None = None
) -> tuple[dict[int, Candidate | None], list[Miss]]:
    """Picks for the given day indexes plus the rules that couldn't be met."""
    rng = rng or random.Random()
    if not rules:
        picks = dict(zip(days, pick_week(candidates, len(days), rng), strict=True))
        return picks, []
    best: dict[int, Candidate | None] | None = None
    best_cost = 0
    for _ in range(ATTEMPTS):
        picks: dict[int, Candidate | None] = {d: None for d in days}
        order = _order(days, rules)
        rng.shuffle(order)  # variety between attempts, and between runs
        for d in order:
            picks[d] = pick_for_day(candidates, picks, d, rules, rng)
        cost = _cost(picks, rules, candidates)
        if best is None or cost < best_cost:
            best, best_cost = picks, cost
        if best_cost == 0:
            break
    assert best is not None
    return best, find_misses(best, rules, candidates)
