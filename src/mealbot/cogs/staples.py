"""Staples = foods marked "on hand" for the household in Mealie. Shopping lists skip them."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mealbot.cogs.common import bot_of


async def _household(interaction: discord.Interaction) -> str:
    return (await bot_of(interaction).mealie.me())["householdSlug"]


def _is_staple(food: dict, household: str) -> bool:
    return household in (food.get("householdsWithIngredientFood") or [])


async def food_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    try:
        foods = await bot_of(interaction).mealie.search_foods(current)
    except Exception:
        return []
    return [app_commands.Choice(name=f["name"][:100], value=f["id"]) for f in foods[:25]]


async def staple_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    try:
        household = await _household(interaction)
        foods = await bot_of(interaction).mealie.all_foods()
    except Exception:
        return []
    matches = [f for f in foods if _is_staple(f, household) and current.lower() in f["name"].lower()]
    return [app_commands.Choice(name=f["name"][:100], value=f["id"]) for f in matches[:25]]


class Staples(commands.GroupCog, group_name="staples", group_description="Foods to leave off shopping lists"):
    async def _set(self, interaction: discord.Interaction, food_id: str, on: bool) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        household = await _household(interaction)
        foods = {f["id"]: f for f in await bot.mealie.all_foods()}
        food = foods.get(food_id) or next((f for f in foods.values() if f["name"].lower() == food_id.lower()), None)
        if food is None:
            if not on:
                await interaction.followup.send(f"I don't know a food called “{food_id}”.")
                return
            food = await bot.mealie.create_food(food_id)
        households = set(food.get("householdsWithIngredientFood") or [])
        households = households | {household} if on else households - {household}
        food["householdsWithIngredientFood"] = sorted(households)
        await bot.mealie.update_food(food)
        verb = "will be left off" if on else "will appear on"
        await interaction.followup.send(f"**{food['name']}** {verb} shopping lists from now on. "
                                        "(Lists you've already made aren't changed.)")

    @app_commands.command(description="Mark a food as a staple you always have")
    @app_commands.autocomplete(food=food_autocomplete)
    async def add(self, interaction: discord.Interaction, food: str) -> None:
        await self._set(interaction, food, True)

    @app_commands.command(description="Stop treating a food as a staple")
    @app_commands.autocomplete(food=staple_autocomplete)
    async def remove(self, interaction: discord.Interaction, food: str) -> None:
        await self._set(interaction, food, False)

    @app_commands.command(name="list", description="Show your staples")
    async def list_(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        household = await _household(interaction)
        foods = sorted(f["name"] for f in await bot_of(interaction).mealie.all_foods() if _is_staple(f, household))
        text = ", ".join(foods) if foods else "No staples yet. Add some with `/staples add`."
        await interaction.followup.send(embed=discord.Embed(title="Staples", description=text[:4000]))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Staples())
