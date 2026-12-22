"""Meal-plan operations backed by Mealie."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from mealbot.mealie.client import MealieClient
from mealbot.planner.generate import Candidate, scale_for
from mealbot.planner.rules import norm_tag
from mealbot.planner.week import week_start


@dataclass
class PlannedDinner:
    date: dt.date
    recipe_id: str
    slug: str
    name: str
    recipe_servings: float
    servings: int

    @property
    def scale(self) -> float:
        return scale_for(self.recipe_servings, self.servings)


def recipe_servings(recipe: dict) -> float:
    return float(recipe.get("recipeServings") or recipe.get("recipeYieldQuantity") or 0)


def recipe_tags(recipe: dict) -> frozenset[str]:
    """Lower-case names and slugs of a recipe's tags, so a rule matches either."""
    out: set[str] = set()
    for t in recipe.get("tags") or []:
        out.update(norm_tag(v) for v in (t.get("name"), t.get("slug")) if v)
    return frozenset(out)


async def load_candidates(client: MealieClient, today: dt.date, recent_days: int) -> list[Candidate]:
    recipes = await client.all_recipes()
    ratings = await client.my_ratings()
    since = today - dt.timedelta(days=recent_days)
    recent = await client.recipes_made_since(since) if recent_days else set()
    if recent_days:
        for entry in await client.mealplans(since, today + dt.timedelta(days=13)):
            if entry.get("recipeId"):
                recent.add(entry["recipeId"])
    return [
        Candidate(
            id=r["id"],
            slug=r["slug"],
            name=r["name"],
            servings=recipe_servings(r),
            rating=ratings.get(r["id"]) or r.get("rating"),
            recent=r["id"] in recent,
            tags=recipe_tags(r),
        )
        for r in recipes
    ]


async def dinners(client: MealieClient, start: dt.date) -> list[dict]:
    entries = await client.mealplans(start, start + dt.timedelta(days=6))
    return [e for e in entries if e.get("entryType") == "dinner"]


def servings_of(entry: dict) -> int | None:
    recipe = entry.get("recipe") or {}
    base = recipe_servings(recipe)
    scale = entry.get("recipeScale") or 1
    return round(base * scale) if base else None


async def default_week(client: MealieClient, today: dt.date) -> dt.date:
    """The week /plan show, /plan set and /list make act on when none is given:
    next week if it already has dinners planned, otherwise this week."""
    this_week = week_start(today)
    next_week = this_week + dt.timedelta(days=7)
    return next_week if await dinners(client, next_week) else this_week


async def save_dinners(client: MealieClient, planned: list[PlannedDinner]) -> None:
    """Write dinners to Mealie, replacing any dinner already planned on those dates."""
    if not planned:
        return
    dates = {p.date for p in planned}
    existing = await client.mealplans(min(dates), max(dates))
    for entry in existing:
        if entry.get("entryType") == "dinner" and dt.date.fromisoformat(entry["date"]) in dates:
            await client.delete_mealplan(entry["id"])
    for p in sorted(planned, key=lambda p: p.date):
        await client.create_mealplan(p.date, p.recipe_id, p.scale)
