import datetime as dt
import re
from types import SimpleNamespace

import discord

from mealbot.planner.generate import Candidate
from mealbot.state import UserPrefs
from mealbot.ui import shopping_view
from mealbot.ui.plan_view import MakeListButton, PlanSession
from mealbot.ui.shopping_view import CheckSelect, ListButton

LIST_ID = "0b6f1f8e-2a3b-4c5d-9e8f-0123456789ab"


def make_list(n, checked=()):
    return {"id": LIST_ID, "name": "Week of 2026-12-27", "listItems": [
        {"id": f"i{k}", "display": f"item {k:02d}", "checked": k in checked,
         "label": {"name": "Produce"} if k % 2 else None} for k in range(n)]}


def components(view):
    """View children, unwrapping DynamicItems to the Discord component they hold."""
    return [getattr(c, "item", c) for c in view.children]


def custom_ids(view):
    return [c.custom_id for c in components(view)]


async def test_shopping_render_paginates_and_ids_round_trip():
    embed, view = shopping_view.render(make_list(30, checked={1}), 0)
    assert "page 1/2" in embed.footer.text and "1/30 checked" in embed.footer.text
    select = components(view)[0]
    assert len(select.options) == 25 and select.max_values == 25
    for cid in custom_ids(view):
        assert len(cid) <= 100
        assert any(re.fullmatch(cls.__discord_ui_compiled_template__, cid) for cls in (CheckSelect, ListButton))
    # checked items sort last, so item 1 is on page 2
    embed, view = shopping_view.render(make_list(30, checked={1}), 1)
    assert "~~item 01~~" in embed.description
    assert [o.default for o in components(view)[0].options].count(True) == 1


async def test_shopping_render_empty_list():
    embed, view = shopping_view.render(make_list(0), 0)
    assert "empty" in embed.description
    assert all(isinstance(c, discord.ui.Button) for c in components(view))


def fake_bot():
    return SimpleNamespace(settings=SimpleNamespace(public_url="http://mealie"), plan_sessions={})


async def test_plan_session_flow():
    cands = [Candidate(str(i), f"r{i}", f"Recipe {i}", 2) for i in range(10)]
    s = PlanSession(fake_bot(), 1, dt.date(2026, 12, 27), UserPrefs((0, 2, 4), 4), cands, "home")
    assert sum(1 for c in s.children if c.row in (0, 1)) == 7  # day toggles
    assert "**none**" in s.embed().description  # picker opens with nothing selected
    assert s.default_days == (0, 2, 4)
    assert next(c for c in s.children if getattr(c, "action", "") == "generate").disabled
    defaults = next(c for c in s.children if getattr(c, "action", "") == "use_defaults")
    assert defaults.label == "Use default days"
    s.days = set(s.default_days)
    s._build()
    assert "Sun, Tue, Thu" in s.embed().description
    s.generate()
    s._build()
    assert sorted(s.picks) == [0, 2, 4]
    assert len({c.id for c in s.picks.values()}) == 3
    before = s.picks[2]
    s.swap(2)
    assert s.picks[2] != before and s.picks[2].id not in {s.picks[0].id, s.picks[4].id}
    s.set_day(6, cands[9], 6)
    assert 6 in s.picks and s.day_servings[6] == 6
    s._build()
    assert len(s.children) <= 25
    text = s.embed().description
    assert "serves 4" in text and "serves 6" in text and "Recipe 9" in text


async def test_make_list_button_round_trip():
    b = MakeListButton(dt.date(2026, 12, 27))
    m = re.fullmatch(MakeListButton.__discord_ui_compiled_template__, b.custom_id)
    assert m and m["start"] == "2026-12-27"


async def test_plan_draft_reports_rule_misses_and_swap_keeps_rules():
    from mealbot.planner.rules import Rule

    cands = [Candidate(str(i), f"r{i}", f"Recipe {i}", 2, tags=frozenset({"fish"}) if i < 2 else frozenset())
             for i in range(8)]
    s = PlanSession(fake_bot(), 1, dt.date(2026, 12, 27), UserPrefs((0, 1, 2), 4), cands, "home",
                    [Rule("fish", 1, 1)])
    s.days = {0, 1, 2}  # the picker opens empty
    s.generate()
    fields = {f.name: f.value for f in s.embed().fields}
    assert fields["Rules"].startswith("All 1 rule(s) met")
    day = next(d for d, c in s.picks.items() if "fish" in c.tags)
    s.swap(day)
    assert "fish" in s.picks[day].tags  # the only fish night stays a fish night
    s.rules = [Rule("pie", 1, 1)]
    assert "Rules not met" in {f.name for f in s.embed().fields}

class FakeMealie:
    def __init__(self, sl):
        self.sl, self.updated = sl, []

    async def get_shopping_list(self, list_id):
        return self.sl

    async def update_list_items(self, items):
        self.updated = [(i["id"], i["checked"]) for i in items]


async def test_stale_select_does_not_undo_other_users_ticks():
    # Ryan's message was drawn with nothing ticked. Maddie then ticked item 1 (now checked in Mealie).
    # Ryan ticks item 0 on his stale message: item 1 must stay ticked.
    _, view = shopping_view.render(make_list(3), 0)
    select = components(view)[0]
    inst = await CheckSelect.from_custom_id(None, select, re.fullmatch(CheckSelect.__discord_ui_compiled_template__,
                                                                      select.custom_id))
    mealie = FakeMealie(make_list(3, checked={1}))
    calls = []

    async def noop(*a, **k):
        calls.append(1)

    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=noop), data={"values": ["i0"]}, message=SimpleNamespace(id=1),
        client=SimpleNamespace(mealie=mealie, list_messages={}), edit_original_response=noop)
    await inst.callback(interaction)
    assert mealie.updated == [("i0", True)]


async def test_add_button_and_item_splitting():
    from mealbot.shopping import split_items
    assert split_items("milk, bin bags\nbread,, ") == ["milk", "bin bags", "bread"]
    _, view = shopping_view.render(make_list(2), 0)
    assert any(c.custom_id.endswith(":add") for c in components(view) if isinstance(c, discord.ui.Button))


async def test_no_defaults_button_without_saved_days():
    s = PlanSession(fake_bot(), 1, dt.date(2026, 12, 27), UserPrefs((), 4), [], "home")
    assert not any(getattr(c, "action", "") == "use_defaults" for c in s.children)
