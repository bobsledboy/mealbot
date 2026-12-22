from __future__ import annotations

import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from mealbot.cogs.common import WEEK_CHOICES, bot_of, recipe_autocomplete, resolve_week
from mealbot.planner.generate import scale_for
from mealbot.planner.service import recipe_servings
from mealbot.planner.week import list_name
from mealbot.shopping import NoPlanError, build_list, find_list, recipe_scale_on_list, split_items, with_aisles
from mealbot.ui import shopping_view


async def post_list(interaction: discord.Interaction, sl: dict, content: str | None = None) -> None:
    sl = await with_aisles(bot_of(interaction).mealie, sl)
    embed, view = shopping_view.render(sl, 0)
    msg = await interaction.followup.send(content=content, embed=embed, view=view, wait=True)
    await shopping_view.track(bot_of(interaction), sl["id"], msg)


async def send_list_for_week(interaction: discord.Interaction, start: dt.date, rebuild: bool) -> None:
    """Build (or reuse) the week's list and post it. The interaction must already be deferred."""
    bot = bot_of(interaction)
    try:
        sl, created = await build_list(bot.mealie, start, rebuild=rebuild)
    except NoPlanError:
        await interaction.followup.send(f"No dinners are planned for the week of {start:%b %d}. "
                                        "Plan some with `/plan week` first.")
        return
    note = None if created else ("This week's list already exists, so here it is. Use `/list make rebuild:True` "
                                 "to remake it from the current plan.")
    await post_list(interaction, sl, note)


async def _list_or_new(bot, start: dt.date) -> dict:
    sl = await find_list(bot.mealie, start)
    return sl or await bot.mealie.create_shopping_list(list_name(start))


class Shopping(commands.GroupCog, group_name="list", group_description="Shopping lists"):
    @app_commands.command(description="Make the shopping list from the week's dinner plan")
    @app_commands.choices(week=WEEK_CHOICES)
    @app_commands.describe(rebuild="Throw away the existing list (and its ticks) and make it again")
    async def make(self, interaction: discord.Interaction, week: app_commands.Choice[str] | None = None,
                   rebuild: bool = False) -> None:
        await interaction.response.defer(thinking=True)
        start = await resolve_week(bot_of(interaction), week)
        await send_list_for_week(interaction, start, rebuild)

    @app_commands.command(description="Show the shopping list")
    @app_commands.choices(week=WEEK_CHOICES)
    async def show(self, interaction: discord.Interaction, week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        start = await resolve_week(bot, week)
        sl = await find_list(bot.mealie, start)
        if not sl:
            await interaction.followup.send(f"There's no list for the week of {start:%b %d} yet — use `/list make`.")
            return
        await post_list(interaction, sl)

    @app_commands.command(name="add-recipe", description="Add a recipe's ingredients to the list")
    @app_commands.autocomplete(name=recipe_autocomplete)
    @app_commands.choices(week=WEEK_CHOICES)
    async def add_recipe(self, interaction: discord.Interaction, name: str,
                         servings: app_commands.Range[int, 1, 50] | None = None,
                         week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        start = await resolve_week(bot, week)
        recipe = await bot.mealie.get_recipe(name)
        servings = servings or bot.state.prefs(interaction.user.id).servings
        sl = await _list_or_new(bot, start)
        await bot.mealie.add_recipes_to_list(sl["id"], [(recipe["id"], scale_for(recipe_servings(recipe), servings))])
        sl = await bot.mealie.get_shopping_list(sl["id"])
        await post_list(interaction, sl, f"Added **{recipe['name']}** (serves {servings}).")

    @app_commands.command(description="Add your own items (milk, bin bags…) to the list")
    @app_commands.describe(items="One or more items, separated by commas")
    @app_commands.choices(week=WEEK_CHOICES)
    async def add(self, interaction: discord.Interaction, items: str,
                  week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        notes = split_items(items)
        if not notes:
            await interaction.followup.send("Tell me what to add, e.g. `/list add items:milk, bin bags`.")
            return
        start = await resolve_week(bot, week)
        sl = await _list_or_new(bot, start)
        await bot.mealie.add_list_items(sl["id"], notes)
        sl = await bot.mealie.get_shopping_list(sl["id"])
        await post_list(interaction, sl, f"{interaction.user.display_name} added: {', '.join(notes)}")

    @app_commands.command(name="remove-recipe", description="Take a recipe's ingredients off the list")
    @app_commands.autocomplete(name=recipe_autocomplete)
    @app_commands.choices(week=WEEK_CHOICES)
    async def remove_recipe(self, interaction: discord.Interaction, name: str,
                            week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        start = await resolve_week(bot, week)
        recipe = await bot.mealie.get_recipe(name)
        sl = await find_list(bot.mealie, start)
        scale = recipe_scale_on_list(sl, recipe["id"]) if sl else None
        if not sl or scale is None:
            await interaction.followup.send(f"**{recipe['name']}** isn't on that week's list.")
            return
        await bot.mealie.remove_recipe_from_list(sl["id"], recipe["id"], scale)
        sl = await bot.mealie.get_shopping_list(sl["id"])
        await post_list(interaction, sl, f"Removed **{recipe['name']}**.")

    @app_commands.command(name="clear-checked", description="Remove ticked items from the list")
    @app_commands.choices(week=WEEK_CHOICES)
    async def clear_checked(self, interaction: discord.Interaction,
                            week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        start = await resolve_week(bot, week)
        sl = await find_list(bot.mealie, start)
        if not sl:
            await interaction.followup.send("There's no list for that week.")
            return
        await bot.mealie.delete_list_items([i["id"] for i in sl.get("listItems") or [] if i.get("checked")])
        await post_list(interaction, await bot.mealie.get_shopping_list(sl["id"]))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Shopping())
