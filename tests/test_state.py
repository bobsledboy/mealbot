from mealbot.state import DEFAULT_DAYS, State, UserPrefs


def test_prefs_round_trip(tmp_path):
    s = State(tmp_path / "x" / "db.sqlite", default_servings=4)
    assert s.prefs(1) == UserPrefs(DEFAULT_DAYS, 4)
    s.save_prefs(1, UserPrefs((4, 0, 2), 6))
    assert s.prefs(1) == UserPrefs((0, 2, 4), 6)
    s.save_prefs(1, UserPrefs((), 2))
    assert s.prefs(1) == UserPrefs((), 2)
    assert s.prefs(2).servings == 4
