"""Create recipes in Mealie from a URL or pasted text, then structure their ingredients."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from mealbot.importer.ingredients import NormalizeResult, normalize_ingredients
from mealbot.importer.metric import Detection, detect
from mealbot.importer.template import ParsedRecipe, looks_like_json, parse_template
from mealbot.mealie.client import MealieClient


@dataclass
class ImportResult:
    slug: str
    recipe: dict
    unparsed: list[str]
    new_foods: list[str]
    measures: Detection


async def _finish(client: MealieClient, slug: str) -> ImportResult:
    result: NormalizeResult = await normalize_ingredients(client, slug)
    return ImportResult(slug, result.recipe, result.unparsed, result.new_foods, detect(result.recipe))


async def import_url(client: MealieClient, url: str) -> ImportResult:
    slug = await client.create_recipe_from_url(url)
    return await _finish(client, slug)


async def import_text(client: MealieClient, text: str) -> ImportResult:
    """Pasted text: schema.org Recipe JSON, or the mealbot text template."""
    if looks_like_json(text):
        slug = await client.create_recipe_from_json(text)
        return await _finish(client, slug)
    parsed = parse_template(text)  # raises TemplateError with a user-facing message
    slug = await create_from_template(client, parsed)
    return await _finish(client, slug)


async def create_from_template(client: MealieClient, parsed: ParsedRecipe) -> str:
    slug = await client.create_recipe(parsed.name)
    recipe = await client.get_recipe(slug)

    recipe["description"] = parsed.description
    if parsed.servings:
        recipe["recipeServings"] = parsed.servings
    recipe["prepTime"] = parsed.prep or None
    recipe["performTime"] = parsed.cook or None
    recipe["totalTime"] = parsed.total or None
    recipe["tags"] = [await client.get_or_create_tag(t) for t in parsed.tags]
    recipe["recipeIngredient"] = [
        {
            "title": ing.title or "",
            "note": ing.text,
            "originalText": ing.text,
            "quantity": 0,
            "unit": None,
            "food": None,
            "referenceId": str(uuid.uuid4()),
        }
        for ing in parsed.ingredients
    ]
    recipe["recipeInstructions"] = [
        {"id": str(uuid.uuid4()), "title": "", "text": step, "ingredientReferences": []}
        for step in parsed.instructions
    ]
    notes = []
    if parsed.notes:
        notes.append({"title": "Notes", "text": parsed.notes})
    if parsed.source_url:
        recipe["orgURL"] = parsed.source_url
    elif parsed.source:
        notes.append({"title": "Source", "text": parsed.source})
    recipe["notes"] = notes

    await client.update_recipe(slug, recipe)
    return slug
