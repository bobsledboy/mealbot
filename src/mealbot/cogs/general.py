from __future__ import annotations

import io

import discord
from discord import app_commands
from discord.ext import commands

from mealbot.cogs.common import bot_of
from mealbot.importer.template import CHATBOT_PROMPT
from mealbot.mealie.client import MealieError, version_is_tested

HELP = """\
**Recipes**
`/recipe import url` — import from a web page
`/recipe paste [file]` — add from pasted text (see `/help paste`)
`/recipe search query` · `/recipe show name`
`/recipe rate` · `/recipe note` · `/recipe made` · `/recipe tag` · `/recipe delete`

**Dinner plan**
`/plan week` — pick days, get a draft, swap meals, confirm
`/plan show` · `/plan set day recipe servings` · `/plan clear`
`/plan defaults [days] [servings]`

**Shopping list**
`/list make [rebuild]` — from the week's plan
`/list show` · `/list add-recipe` · `/list remove-recipe` · `/list clear-checked`

**Staples** (always left off lists)
`/staples add food` · `/staples remove food` · `/staples list`

`/status` — check the connection to Mealie

Commands that take a week act on next week if it's already planned, otherwise this week.
"""

PASTE_HELP = """\
`/recipe paste` takes either schema.org Recipe JSON or this plain-text format:
```
Title: Chicken Tikka Masala
Servings: 4
Prep: 20 min
Cook: 40 min
Tags: indian, chicken
Ingredients:
# Marinade
- 1.5 lb chicken thighs
- 1 cup plain yogurt
Instructions:
1. Marinate the chicken...
2. ...
Notes: Better the next day.
Source: Cookbook name, p. 112
```
For a cookbook photo, give your chatbot the photo with the prompt attached here, then paste its answer.
"""


class General(commands.Cog):
    @app_commands.command(description="How to use mealbot")
    @app_commands.choices(topic=[app_commands.Choice(name="paste format", value="paste")])
    async def help(self, interaction: discord.Interaction, topic: app_commands.Choice[str] | None = None) -> None:
        if topic and topic.value == "paste":
            prompt = discord.File(io.BytesIO(CHATBOT_PROMPT.encode()), filename="chatbot-prompt.txt")
            await interaction.response.send_message(PASTE_HELP, file=prompt, ephemeral=True)
            return
        await interaction.response.send_message(embed=discord.Embed(title="mealbot", description=HELP),
                                                ephemeral=True)

    @app_commands.command(description="Check the connection to Mealie")
    async def status(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True, ephemeral=True)
        bot = bot_of(interaction)
        try:
            about = await bot.mealie.about()
            me = await bot.mealie.me()
            recipes = await bot.mealie.search_recipes("", limit=1)
        except MealieError as e:
            await interaction.followup.send(f"❌ Can't reach Mealie at {bot.settings.mealie_url}: {e}")
            return
        warn = "" if version_is_tested(about["version"]) else " (not a version mealbot was tested with)"
        await interaction.followup.send(
            f"✅ Connected to Mealie {about['version']}{warn} as **{me.get('username')}**, household "
            f"**{me.get('household')}**. {'Recipes found.' if recipes else 'No recipes yet.'}")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(General())
