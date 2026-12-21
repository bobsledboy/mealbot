"""Helpers shared by the command cogs."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from mealbot.planner.service import default_week
from mealbot.planner.week import week_start

if TYPE_CHECKING:
    from mealbot.bot import MealBot

WEEK_CHOICES = [app_commands.Choice(name="this week", value="this"),
                app_commands.Choice(name="next week", value="next")]
DAY_CHOICES = [app_commands.Choice(name=n, value=i) for i, n in
               enumerate(["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"])]


def bot_of(interaction: discord.Interaction) -> MealBot:
    return interaction.client  # type: ignore[return-value]


def today() -> dt.date:
    return dt.date.today()


async def resolve_week(bot: MealBot, choice: app_commands.Choice[str] | None) -> dt.date:
    if choice is None:
        return await default_week(bot.mealie, today())
    start = week_start(today())
    return start + dt.timedelta(days=7) if choice.value == "next" else start


async def recipe_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    bot = bot_of(interaction)
    try:
        recipes = await bot.mealie.search_recipes(current, limit=25)
    except Exception:
        return []
    return [app_commands.Choice(name=r["name"][:100], value=r["slug"]) for r in recipes]


async def group_slug(bot: MealBot) -> str:
    return (await bot.mealie.me())["groupSlug"]
