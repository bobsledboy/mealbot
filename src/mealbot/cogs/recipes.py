from __future__ import annotations

import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from mealbot.cogs.common import bot_of, group_slug, recipe_autocomplete
from mealbot.importer.metric import metricize
from mealbot.importer.service import ImportResult, import_text, import_url
from mealbot.mealie.client import MealieError
from mealbot.ui.embeds import attach_image, recipe_embed, recipe_url

MAX_PASTE_FILE = 200_000


async def send_recipe(interaction: discord.Interaction, slug: str, *, content: str | None = None,
                      full: bool = True, recipe: dict | None = None) -> None:
    bot = bot_of(interaction)
    recipe = recipe or await bot.mealie.get_recipe(slug)
    ratings = await bot.mealie.my_ratings()
    last_made = await bot.mealie.last_made(slug)
    url = recipe_url(bot.settings.public_url, await group_slug(bot), slug)
    embed = recipe_embed(recipe, url, rating=ratings.get(recipe["id"]), last_made=last_made, full=full)
    files = attach_image(embed, await bot.mealie.recipe_image(recipe["id"]))
    await interaction.followup.send(content=content, embed=embed, files=files)


def import_summary(result: ImportResult) -> str:
    msg = f"✅ Imported **{result.recipe['name']}**."
    if result.unparsed:
        lines = "\n".join(f"• {t}" for t in result.unparsed[:10])
        msg += ("\nThese ingredient lines couldn't be matched to a food, so they'll appear on shopping "
                f"lists as plain text (fix them in Mealie if you like):\n{lines}")
    return msg[:2000]


class PasteModal(discord.ui.Modal, title="Paste a recipe"):
    text = discord.ui.TextInput(
        label="Recipe text (template or JSON)",
        style=discord.TextStyle.paragraph,
        max_length=4000,
        placeholder="Title: ...\nServings: 4\nIngredients:\n- ...\nInstructions:\n1. ...",
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        result = await import_text(bot_of(interaction).mealie, self.text.value)
        await send_recipe(interaction, result.slug, content=import_summary(result), recipe=result.recipe)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        await interaction.client.tree.on_error(interaction, app_commands.CommandInvokeError(None, error))  # type: ignore


class Recipes(commands.GroupCog, group_name="recipe", group_description="Import and manage recipes"):
    @app_commands.command(name="import", description="Import a recipe from a web page")
    @app_commands.describe(url="Link to the recipe page")
    async def import_(self, interaction: discord.Interaction, url: str) -> None:
        await interaction.response.defer(thinking=True)
        try:
            result = await import_url(bot_of(interaction).mealie, url)
        except MealieError as e:
            await interaction.followup.send(
                f"⚠️ Couldn't import that page ({e}).\nIf the site isn't supported, copy the recipe and use "
                "`/recipe paste` instead (`/help paste` shows the format).")
            return
        await send_recipe(interaction, result.slug, content=import_summary(result), recipe=result.recipe)

    @app_commands.command(description="Add a recipe by pasting text (see /help paste for the format)")
    @app_commands.describe(file="Optional: a .txt or .json file, for recipes longer than 4000 characters")
    async def paste(self, interaction: discord.Interaction, file: discord.Attachment | None = None) -> None:
        if file is None:
            await interaction.response.send_modal(PasteModal())
            return
        if file.size > MAX_PASTE_FILE:
            await interaction.response.send_message("That file is too big for a recipe.", ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        text = (await file.read()).decode("utf-8", errors="replace")
        result = await import_text(bot_of(interaction).mealie, text)
        await send_recipe(interaction, result.slug, content=import_summary(result), recipe=result.recipe)

    @app_commands.command(description="Search saved recipes")
    async def search(self, interaction: discord.Interaction, query: str) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        recipes = await bot.mealie.search_recipes(query, limit=15)
        if not recipes:
            await interaction.followup.send(f"No recipes match **{query}**.")
            return
        ratings = await bot.mealie.my_ratings()
        gslug = await group_slug(bot)
        lines = []
        for r in recipes:
            rating = ratings.get(r["id"]) or r.get("rating")
            stars = f" · {rating:g}★" if rating else ""
            lines.append(f"• [{r['name']}]({recipe_url(bot.settings.public_url, gslug, r['slug'])}){stars}")
        embed = discord.Embed(title=f"Recipes matching “{query}”", description="\n".join(lines))
        await interaction.followup.send(embed=embed)

    @app_commands.command(description="Show a recipe")
    @app_commands.autocomplete(name=recipe_autocomplete)
    @app_commands.describe(name="Start typing a recipe name")
    async def show(self, interaction: discord.Interaction, name: str) -> None:
        await interaction.response.defer(thinking=True)
        await send_recipe(interaction, name)

    @app_commands.command(description="Rate a recipe from 1 to 5 stars")
    @app_commands.autocomplete(name=recipe_autocomplete)
    async def rate(self, interaction: discord.Interaction, name: str,
                   stars: app_commands.Range[int, 1, 5]) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        await bot.mealie.set_rating(name, stars)
        recipe = await bot.mealie.get_recipe(name)
        await interaction.followup.send(f"Rated **{recipe['name']}** {'★' * stars}{'☆' * (5 - stars)}.")

    @app_commands.command(description="Add a note to a recipe")
    @app_commands.autocomplete(name=recipe_autocomplete)
    async def note(self, interaction: discord.Interaction, name: str, text: str) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        recipe = await bot.mealie.get_recipe(name)
        notes = (recipe.get("notes") or []) + [
            {"title": f"Note ({dt.date.today():%b %d %Y})", "text": text}]
        await bot.mealie.patch_recipe(name, {"notes": notes})
        await interaction.followup.send(f"📝 Added a note to **{recipe['name']}**.")

    @app_commands.command(description="Mark a recipe as made today")
    @app_commands.autocomplete(name=recipe_autocomplete)
    async def made(self, interaction: discord.Interaction, name: str) -> None:
        await interaction.response.defer(thinking=True)
        recipe = await bot_of(interaction).mealie.set_last_made(name, dt.datetime.now(dt.UTC))
        await interaction.followup.send(f"🍽️ Marked **{recipe['name']}** as made today.")

    @app_commands.command(description="Add tags to a recipe")
    @app_commands.autocomplete(name=recipe_autocomplete)
    @app_commands.describe(tags="Comma-separated, e.g. weeknight, vegetarian")
    async def tag(self, interaction: discord.Interaction, name: str, tags: str) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        recipe = await bot.mealie.get_recipe(name)
        current = recipe.get("tags") or []
        have = {t["name"].lower() for t in current}
        for t in (t.strip() for t in tags.split(",")):
            if t and t.lower() not in have:
                current.append(await bot.mealie.get_or_create_tag(t))
                have.add(t.lower())
        await bot.mealie.patch_recipe(name, {"tags": current})
        await interaction.followup.send(
            f"🏷️ **{recipe['name']}** tags: {', '.join(t['name'] for t in current) or 'none'}")

    @app_commands.command(description="Convert a recipe (or all saved recipes) to metric")
    @app_commands.autocomplete(name=recipe_autocomplete)
    @app_commands.describe(name="Leave empty to convert every saved recipe")
    async def metric(self, interaction: discord.Interaction, name: str | None = None) -> None:
        await interaction.response.defer(thinking=True)
        mealie = bot_of(interaction).mealie
        if name:
            recipe = await metricize(mealie, name)
            await send_recipe(interaction, name, content="📏 Converted to metric.", recipe=recipe)
            return
        slugs = [r["slug"] for r in await mealie.all_recipes()]
        for slug in slugs:
            await metricize(mealie, slug)
        await interaction.followup.send(f"📏 Checked {len(slugs)} recipes and converted any US measures to metric.")

    @app_commands.command(description="Delete a recipe")
    @app_commands.autocomplete(name=recipe_autocomplete)
    async def delete(self, interaction: discord.Interaction, name: str) -> None:
        bot = bot_of(interaction)
        recipe = await bot.mealie.get_recipe(name)
        view = ConfirmDelete(interaction.user.id, name, recipe["name"])
        await interaction.response.send_message(
            f"Delete **{recipe['name']}** from Mealie? This can't be undone.", view=view, ephemeral=True)


class ConfirmDelete(discord.ui.View):
    def __init__(self, user_id: int, slug: str, name: str):
        super().__init__(timeout=120)
        self.user_id, self.slug, self.name = user_id, slug, name

    @discord.ui.button(label="Delete", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await bot_of(interaction).mealie.delete_recipe(self.slug)
        await interaction.response.edit_message(content=f"🗑️ Deleted **{self.name}**.", view=None)

    @discord.ui.button(label="Keep it", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(content="Nothing deleted.", view=None)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Recipes())
