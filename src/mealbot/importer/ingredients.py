"""Turn a recipe's free-text ingredient lines into structured Mealie ingredients.

Mealie imports ingredients as plain text. Shopping lists can only merge lines and
skip staples when each ingredient points at a real Mealie food (and unit), so after
every import we run Mealie's own (non-AI) parser and create any missing foods/units.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from mealbot.mealie.client import MealieClient

log = logging.getLogger(__name__)

# Below this parser confidence an ingredient is kept as plain text.
MIN_CONFIDENCE = 0.85


def _keys(item: dict) -> set[str]:
    keys = {item.get("name"), item.get("pluralName"), item.get("abbreviation"), item.get("pluralAbbreviation")}
    keys |= {a.get("name") for a in item.get("aliases") or []}
    return {k.strip().lower() for k in keys if k and k.strip()}


class _Catalog:
    """Name -> existing food/unit, creating new ones on demand."""

    def __init__(self, items: list[dict], create):
        self._by_key: dict[str, dict] = {}
        for item in items:
            self._add(item)
        self._create = create
        self.created: list[str] = []

    def _add(self, item: dict) -> None:
        for key in _keys(item):
            self._by_key.setdefault(key, item)

    async def resolve(self, parsed: dict | None) -> dict | None:
        if not parsed or not (parsed.get("name") or "").strip():
            return None
        if parsed.get("id"):
            return parsed
        name = parsed["name"].strip()
        found = self._by_key.get(name.lower())
        if found:
            return found
        item = await self._create(name)
        self._add(item)
        self.created.append(name)
        return item


@dataclass
class NormalizeResult:
    recipe: dict
    parsed: int
    unparsed: list[str]
    new_foods: list[str]


def _raw_text(ing: dict) -> str:
    return (ing.get("originalText") or ing.get("note") or ing.get("display") or "").strip()


async def normalize_ingredients(client: MealieClient, slug: str) -> NormalizeResult:
    recipe = await client.get_recipe(slug)
    ingredients: list[dict] = recipe.get("recipeIngredient") or []

    todo = [(i, _raw_text(ing)) for i, ing in enumerate(ingredients) if not ing.get("food") and _raw_text(ing)]
    if not todo:
        return NormalizeResult(recipe, 0, [], [])

    results = await client.parse_ingredients([text for _, text in todo])
    foods = _Catalog(await client.all_foods(), client.create_food)
    units = _Catalog(await client.all_units(), client.create_unit)

    unparsed: list[str] = []
    parsed_count = 0
    for (index, raw), result in zip(todo, results, strict=True):
        parsed = result.get("ingredient") or {}
        confidence = (result.get("confidence") or {}).get("average") or 0
        if not (parsed.get("food") or {}).get("name") or confidence < MIN_CONFIDENCE:
            unparsed.append(raw)
            continue
        ing = ingredients[index]
        ing["food"] = await foods.resolve(parsed.get("food"))
        ing["unit"] = await units.resolve(parsed.get("unit"))
        ing["quantity"] = parsed.get("quantity") or 0
        ing["note"] = parsed.get("note") or ""
        ing["originalText"] = raw
        parsed_count += 1

    if parsed_count:
        recipe["recipeIngredient"] = ingredients
        recipe = await client.update_recipe(slug, recipe)
    return NormalizeResult(recipe, parsed_count, unparsed, foods.created)
