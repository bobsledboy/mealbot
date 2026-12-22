"""Shopping-list operations backed by Mealie."""

from __future__ import annotations

import datetime as dt

from mealbot.mealie.client import MealieClient
from mealbot.planner.service import dinners
from mealbot.planner.week import list_name


class NoPlanError(Exception):
    pass


async def find_list(client: MealieClient, start: dt.date) -> dict | None:
    name = list_name(start)
    for sl in await client.shopping_lists():
        if sl["name"] == name:
            return await client.get_shopping_list(sl["id"])
    return None


async def build_list(client: MealieClient, start: dt.date, rebuild: bool = False) -> tuple[dict, bool]:
    """Create the week's list from its planned dinners. Returns (list, created).

    If the list already exists it is returned unchanged, unless rebuild=True, in which
    case it is deleted and made again from the current plan.
    """
    existing = await find_list(client, start)
    if existing and not rebuild:
        return existing, False
    entries = [e for e in await dinners(client, start) if e.get("recipeId")]
    if not entries:
        raise NoPlanError
    if existing:
        await client.delete_shopping_list(existing["id"])
    sl = await client.create_shopping_list(list_name(start))
    await client.add_recipes_to_list(sl["id"], [(e["recipeId"], e.get("recipeScale") or 1) for e in entries])
    return await client.get_shopping_list(sl["id"]), True


def sorted_items(sl: dict) -> list[dict]:
    """Unchecked first, then grouped by label (store section) and name."""

    def key(item: dict):
        label = (item.get("label") or {}).get("name") or "~"
        return (item.get("checked", False), label.lower(), (item.get("display") or "").lower())

    return sorted(sl.get("listItems") or [], key=key)


def recipe_scale_on_list(sl: dict, recipe_id: str) -> float | None:
    for ref in sl.get("recipeReferences") or []:
        if ref.get("recipeId") == recipe_id:
            return ref.get("recipeQuantity") or 1
    return None


def split_items(text: str) -> list[str]:
    """'milk, bin bags' or one per line -> ['milk', 'bin bags'] (max 25, 100 chars each)."""
    parts = [p.strip() for line in text.splitlines() for p in line.split(",")]
    return [p[:100] for p in parts if p][:25]
