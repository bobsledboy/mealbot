"""End-to-end checks against a real Mealie.

Run with:  MEALIE_TEST_URL=http://localhost:9000 MEALIE_TEST_TOKEN=... uv run pytest -m integration
Use a throwaway Mealie: this creates recipes, plans and lists.
"""

import datetime as dt
import os
import uuid

import pytest

from mealbot.aisles import label_list, set_aisle
from mealbot.importer.service import import_text
from mealbot.mealie.client import MealieClient
from mealbot.planner.service import PlannedDinner, default_week, dinners, load_candidates, save_dinners, servings_of
from mealbot.shopping import build_list, find_list, recipe_scale_on_list

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("MEALIE_TEST_URL"), reason="MEALIE_TEST_URL not set"),
]


@pytest.fixture
async def mealie():
    client = MealieClient(os.environ["MEALIE_TEST_URL"], os.environ["MEALIE_TEST_TOKEN"])
    yield client
    await client.aclose()


def template(name: str, servings: int, *ingredients: str) -> str:
    lines = "\n".join(f"- {i}" for i in ingredients)
    return f"Title: {name}\nServings: {servings}\nTags: test\nIngredients:\n{lines}\nInstructions:\n1. Cook."


async def test_full_week(mealie: MealieClient):
    tag = uuid.uuid4().hex[:6]
    a = await import_text(mealie, template(f"Pasta {tag}", 2, "200 g spaghetti", "2 cloves garlic", "1 tsp salt"))
    b = await import_text(mealie, template(f"Soup {tag}", 4, "1 onion", "2 cloves garlic", "1 tsp salt"))
    assert all(i["food"] for i in a.recipe["recipeIngredient"])

    # salt becomes a staple
    me = await mealie.me()
    salt = next(f for f in await mealie.all_foods() if f["name"] == "salt")
    salt["householdsWithIngredientFood"] = sorted({*salt["householdsWithIngredientFood"], me["householdSlug"]})
    await mealie.update_food(salt)

    # plan both dinners in a far-future week, serving 4
    start = dt.date(2031, 1, 5)  # a Sunday
    planned = [
        PlannedDinner(start, a.recipe["id"], a.slug, a.recipe["name"], 2, 4),
        PlannedDinner(start + dt.timedelta(days=2), b.recipe["id"], b.slug, b.recipe["name"], 4, 4),
    ]
    await save_dinners(mealie, planned)
    await save_dinners(mealie, planned)  # saving again replaces, doesn't duplicate
    entries = await dinners(mealie, start)
    assert len(entries) == 2
    assert [servings_of(e) for e in entries] == [4, 4]
    assert await default_week(mealie, start - dt.timedelta(days=3)) == start  # next week is planned

    # the list merges garlic (2x2 + 2) and skips salt
    sl, created = await build_list(mealie, start)
    assert created
    items = {i["food"]["name"]: i for i in sl["listItems"] if i.get("food")}
    assert "salt" not in items
    assert items["garlic"]["quantity"] == 6
    assert items["spaghetti"]["quantity"] == 400
    again, created = await build_list(mealie, start)
    assert not created and again["id"] == sl["id"]

    # tick an item, then remove a recipe
    item = items["onion"]
    item["checked"] = True
    await mealie.update_list_items([item])
    sl = await find_list(mealie, start)
    assert next(i for i in sl["listItems"] if i["id"] == item["id"])["checked"]
    scale = recipe_scale_on_list(sl, a.recipe["id"])
    assert scale == 2
    await mealie.remove_recipe_from_list(sl["id"], a.recipe["id"], scale)
    sl = await mealie.get_shopping_list(sl["id"])
    names = {i["food"]["name"] for i in sl["listItems"] if i.get("food")}
    assert "spaghetti" not in names and "garlic" in names

    # free-text items (milk, bin bags) sit alongside recipe items and can be ticked and cleared
    await mealie.add_list_items(sl["id"], ["milk", "bin bags"])
    sl = await mealie.get_shopping_list(sl["id"])
    own = {i["display"]: i for i in sl["listItems"] if i["display"] in ("milk", "bin bags")}
    assert set(own) == {"milk", "bin bags"} and not own["milk"]["checked"]
    own["milk"]["checked"] = True
    await mealie.update_list_items([own["milk"]])
    await mealie.delete_list_items([own["milk"]["id"]])
    sl = await mealie.get_shopping_list(sl["id"])
    assert [i["display"] for i in sl["listItems"]].count("milk") == 0
    assert any(i["display"] == "bin bags" for i in sl["listItems"])

    # aisles are guessed, shown on the items, and remembered on the foods
    sl = await label_list(mealie, sl)
    aisles = {i["food"]["name"]: (i.get("label") or {}).get("name") for i in sl["listItems"] if i.get("food")}
    assert aisles["garlic"] == "Fruit & Veg"
    garlic = next(f for f in await mealie.all_foods() if f["name"] == "garlic")
    assert garlic["label"]["name"] == "Fruit & Veg"
    await set_aisle(mealie, "garlic", "Pantry", sl)  # a correction sticks, on the food and the list
    sl = await mealie.get_shopping_list(sl["id"])
    garlic_item = next(i for i in sl["listItems"] if (i.get("food") or {}).get("name") == "garlic")
    assert garlic_item["label"]["name"] == "Pantry"
    bin_bags = next(i for i in sl["listItems"] if i["display"] == "bin bags")  # free text gets an aisle too
    assert bin_bags["label"]["name"] == "Household"

    # ratings and made-it feed the planner
    await mealie.set_rating(a.slug, 5)
    await mealie.set_last_made(b.slug, dt.datetime.now(dt.UTC))
    cands = {c.id: c for c in await load_candidates(mealie, dt.date.today(), 14)}
    assert cands[a.recipe["id"]].rating == 5
    assert cands[b.recipe["id"]].recent

    # tidy up
    await mealie.delete_shopping_list(sl["id"])
    for e in entries:
        await mealie.delete_mealplan(e["id"])
    await mealie.delete_recipe(a.slug)
    await mealie.delete_recipe(b.slug)
