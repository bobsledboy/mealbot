"""Pick dinners for a week from saved recipes.

Rules (deliberately simple; swap this module out to add tag/category rules later):
- never the same recipe twice in one plan
- recipes made or planned recently are only used once fresh ones run out
- higher-rated recipes are slightly more likely (unrated counts as 3 stars)
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    id: str
    slug: str
    name: str
    servings: float  # recipe's own yield; 0 if unknown
    rating: float | None = None
    recent: bool = False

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
