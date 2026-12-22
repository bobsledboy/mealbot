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


# ---- tag rules ----------------------------------------------------------------------------

from mealbot.planner.generate import find_misses, pick_for_day, pick_week_with_rules  # noqa: E402
from mealbot.planner.rules import Rule  # noqa: E402
from mealbot.state import State  # noqa: E402


def tagged(spec):
    """{"fish": ["a", "b"], ...} style: name -> tags."""
    return [Candidate(n, n, n, 4, tags=frozenset(t)) for n, t in spec]


def pool():
    return tagged([(f"fish{i}", {"fish"}) for i in range(2)] + [(f"slow{i}", {"slow"}) for i in range(3)]
                  + [(f"plain{i}", set()) for i in range(6)])


def test_exactly_one_fish_night():
    rule = Rule("fish", 1, 1)
    rng = random.Random(5)
    for _ in range(100):
        picks, misses = pick_week_with_rules(pool(), [0, 1, 2, 3, 4], [rule], rng)
        assert not misses
        assert sum("fish" in c.tags for c in picks.values()) == 1


def test_nothing_slow_on_weekdays_but_weekends_ok():
    rule = Rule("slow", 0, 0, (1, 2, 3, 4, 5))
    rng = random.Random(6)
    for _ in range(100):
        picks, misses = pick_week_with_rules(pool(), list(range(7)), [rule], rng)
        assert not misses
        assert all("slow" not in picks[d].tags for d in range(1, 6))


def test_no_repeats_with_rules():
    picks, _ = pick_week_with_rules(pool(), list(range(7)), [Rule("fish", 1, None)], random.Random(7))
    ids = [c.id for c in picks.values()]
    assert len(ids) == len(set(ids))


def test_unmeetable_rule_still_gives_a_plan_and_reports_the_miss():
    picks, misses = pick_week_with_rules(cands(5), [0, 1, 2], [Rule("fish", 1, 1)], random.Random(8))
    assert all(picks.values())
    assert len(misses) == 1 and misses[0].available == 0
    assert "no saved recipes are tagged" in misses[0].text()


def test_too_few_tagged_recipes():
    _, misses = pick_week_with_rules(pool(), list(range(5)), [Rule("fish", 3, None)], random.Random(9))
    assert len(misses) == 1 and misses[0].count == 2
    assert "only 2 saved" in misses[0].text()


def test_max_unavoidable_when_everything_is_tagged():
    all_slow = tagged([(f"s{i}", {"slow"}) for i in range(4)])
    picks, misses = pick_week_with_rules(all_slow, [1, 2], [Rule("slow", 0, 0, (1, 2))], random.Random(1))
    assert all(picks.values()) and len(misses) == 1 and misses[0].count == 2


def test_rule_ignored_when_no_planned_day_matches():
    picks = {1: pool()[0], 2: pool()[1]}
    assert find_misses(picks, [Rule("slow", 1, 1, (0, 6))], pool()) == []


def test_no_rules_behaves_as_before():
    picks, misses = pick_week_with_rules(cands(3), [0, 1, 2, 3, 4], [], random.Random(1))
    assert misses == [] and [c for c in picks.values() if c] and list(picks.values()).count(None) == 2
    fresh = cands(5, recent={"0", "1", "2"})
    for _ in range(30):
        p, _ = pick_week_with_rules(fresh, [0, 1], [], random.Random())
        assert {c.id for c in p.values()} == {"3", "4"}


def test_rules_still_prefer_fresh_recipes():
    c = tagged([("f0", {"fish"}), ("f1", {"fish"}), ("p0", set()), ("p1", set()), ("p2", set())])
    c[0] = Candidate("f0", "f0", "f0", 4, recent=True, tags=frozenset({"fish"}))
    for _ in range(30):
        picks, _ = pick_week_with_rules(c, [0, 1], [Rule("fish", 1, 1)], random.Random())
        assert "f1" in {x.id for x in picks.values()}


def test_swap_keeps_the_rule_met():
    rule = Rule("fish", 1, 1)
    rng = random.Random(3)
    c = pool()
    for _ in range(50):
        picks, _ = pick_week_with_rules(c, [0, 1, 2], [rule], rng)
        day = next(d for d, x in picks.items() if "fish" in x.tags)
        others = {d: x for d, x in picks.items() if d != day}
        used = {x.id for x in picks.values()}
        new = pick_for_day([x for x in c if x.id not in used], others, day, [rule], rng)
        assert new is not None and "fish" in new.tags


def test_rules_persist_per_user(tmp_path):
    state = State(tmp_path / "s.db", 4)
    r = state.add_rule(1, Rule("fish", 1, 1))
    state.add_rule(2, Rule("slow", 0, 0, (1, 2)))
    assert state.rules(1) == [r] and r.id is not None
    assert state.rules(2)[0].days == (1, 2)
    assert not state.remove_rule(2, r.id)  # someone else's rule
    assert state.remove_rule(1, r.id) and state.rules(1) == []


def test_rule_descriptions():
    assert Rule("fish", 1, 1).describe() == "Exactly 1 “fish” dinner"
    assert Rule("slow", 0, 0, (1, 2, 3, 4, 5)).describe() == "No “slow” dinners on weekdays"
    assert Rule("pasta", 0, 2).describe() == "At most 2 “pasta” dinners"
    assert Rule("veg", 2, None, (0, 6)).describe() == "At least 2 “veg” dinners on weekends"
