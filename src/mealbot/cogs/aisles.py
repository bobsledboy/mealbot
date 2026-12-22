"""Fix which supermarket aisle a food is in. Aisles are guessed automatically (mealbot.aisles)."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from mealbot.aisles import AISLE_NAMES, label_foods, set_aisle
from mealbot.cogs.common import WEEK_CHOICES, bot_of, resolve_week
from mealbot.cogs.staples import food_autocomplete
from mealbot.shopping import find_list

AISLE_CHOICES = [app_commands.Choice(name=n, value=n) for n in AISLE_NAMES]


class Aisles(commands.GroupCog, group_name="aisle", group_description="Which supermarket aisle things are in"):
    @app_commands.command(description="Put a food (or a list item like bin bags) in an aisle")
    @app_commands.autocomplete(food=food_autocomplete)
    @app_commands.choices(aisle=AISLE_CHOICES, week=WEEK_CHOICES)
    async def set(self, interaction: discord.Interaction, food: str, aisle: app_commands.Choice[str],
                  week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        name = food
        if len(food) == 36 and food.count("-") == 4:  # picked from autocomplete: that's a food id
            name = next((f["name"] for f in await bot.mealie.all_foods() if f["id"] == food), food)
        sl = await find_list(bot.mealie, await resolve_week(bot, week))
        await set_aisle(bot.mealie, name, aisle.value, sl)
        await interaction.followup.send(f"**{name}** is now in **{aisle.value}**"
                                        + (", on this week's list too." if sl else "."))

    @app_commands.command(description="Guess an aisle for every food that doesn't have one yet")
    async def fill(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        count = await label_foods(bot_of(interaction).mealie)
        await interaction.followup.send(f"Put {count} foods in an aisle. Fix any I got wrong with `/aisle set`.")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Aisles())
