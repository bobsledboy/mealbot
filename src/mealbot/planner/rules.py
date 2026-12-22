"""Plan rules: how many dinners with a tag a week should have, optionally limited to certain days.

A rule is {tag, min, max, days}. Examples:
  one fish night         -> tag=fish, min=1, max=1, days=every day
  nothing slow on weekdays -> tag=slow, max=0, days=Mon-Fri
Rules are soft: when they can't all be met the plan is still made and the misses are reported.
"""

from __future__ import annotations

from dataclasses import dataclass

from mealbot.planner.week import DAY_NAMES

ALL_DAYS = tuple(range(7))


def norm_tag(text: str) -> str:
    return " ".join(text.strip().lower().split())


@dataclass(frozen=True)
class Rule:
    tag: str  # normalised (lower case)
    min: int = 0
    max: int | None = None  # None = no upper limit
    days: tuple[int, ...] = ALL_DAYS  # 0 = Sunday
    id: int | None = None

    def describe(self) -> str:
        where = "" if set(self.days) == set(ALL_DAYS) else f" on {days_text(self.days)}"
        if self.max == 0:
            return f"No “{self.tag}” dinners{where}"
        if self.max is not None and self.min == self.max:
            return f"Exactly {self.min} “{self.tag}” {_dinners(self.min)}{where}"
        if self.max is not None and self.min:
            return f"{self.min}–{self.max} “{self.tag}” dinners{where}"
        if self.max is not None:
            return f"At most {self.max} “{self.tag}” {_dinners(self.max)}{where}"
        return f"At least {self.min} “{self.tag}” {_dinners(self.min)}{where}"


def _dinners(n: int) -> str:
    return "dinner" if n == 1 else "dinners"


def days_text(days: tuple[int, ...]) -> str:
    s = set(days)
    if s == {1, 2, 3, 4, 5}:
        return "weekdays"
    if s == {0, 6}:
        return "weekends"
    return ", ".join(DAY_NAMES[d] for d in sorted(s))


@dataclass(frozen=True)
class Miss:
    rule: Rule
    count: int
    planned_days: int  # planned days the rule applies to
    available: int  # saved recipes carrying the tag

    @property
    def shortfall(self) -> int:
        if self.count < self.rule.min:
            return self.rule.min - self.count
        return self.count - (self.rule.max or 0)

    def text(self) -> str:
        r = self.rule
        if self.count < r.min:
            why = (f"no saved recipes are tagged “{r.tag}”" if not self.available
                   else f"only {self.available} saved recipe(s) tagged “{r.tag}”" if self.available < r.min
                   else "it didn't fit the other rules")
            return f"{r.describe()} — got {self.count} ({why})"
        return f"{r.describe()} — got {self.count} (not enough other recipes to avoid it)"
