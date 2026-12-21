import datetime as dt
import random

from mealbot.cogs.plan import parse_days
from mealbot.planner.generate import Candidate, pick_one, pick_week, scale_for
from mealbot.planner.week import day_index, fmt_week, list_name, next_plan_week, week_days, week_start


def cands(n, recent=()):
    return [Candidate(str(i), f"r{i}", f"Recipe {i}", 4, recent=str(i) in recent) for i in range(n)]


def test_no_repeats_and_runs_out():
    picks = pick_week(cands(3), 5, random.Random(1))
    ids = [p.id for p in picks if p]
    assert len(ids) == len(set(ids)) == 3
    assert picks[3:] == [None, None]


def test_recent_recipes_only_used_when_fresh_ones_run_out():
    rng = random.Random(2)
    for _ in range(50):
        picks = pick_week(cands(5, recent={"0", "1", "2"}), 2, rng)
        assert {p.id for p in picks} == {"3", "4"}
    picks = pick_week(cands(5, recent={"0", "1", "2"}), 4, rng)
    assert {"3", "4"} <= {p.id for p in picks}


def test_ratings_shift_the_odds():
    good = Candidate("g", "g", "Good", 4, rating=5)
    bad = Candidate("b", "b", "Bad", 4, rating=1)
    rng = random.Random(3)
    counts = {"g": 0, "b": 0}
    for _ in range(4000):
        counts[pick_one([good, bad], set(), rng).id] += 1
    assert 1.8 < counts["g"] / counts["b"] < 2.6  # weights 1.5 vs 0.7


def test_pick_one_excludes():
    assert pick_one(cands(2), {"0", "1"}) is None
    assert pick_one(cands(2), {"0"}).id == "1"


def test_scale():
    assert scale_for(2, 4) == 2
    assert scale_for(6, 4) == 0.667
    assert scale_for(0, 4) == 1


def test_weeks():
    wed = dt.date(2026, 12, 23)
    sun = dt.date(2026, 12, 20)
    assert week_start(wed) == sun
    assert week_start(sun) == sun
    assert next_plan_week(wed) == dt.date(2026, 12, 27)
    assert next_plan_week(sun) == sun
    assert next_plan_week(dt.date(2026, 12, 26)) == dt.date(2026, 12, 27)  # Saturday
    assert [day_index(d) for d in week_days(sun)] == list(range(7))
    assert fmt_week(sun) == "week of Sun Dec 20"
    assert list_name(sun) == "Week of 2026-12-20"


def test_parse_days():
    assert parse_days("sun, Tue thursday") == (0, 2, 4)
    assert parse_days("weekdays") == (1, 2, 3, 4, 5)
    assert parse_days("all") == tuple(range(7))
