from __future__ import annotations

import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from mealbot.config import Settings
from mealbot.diagnostics import ErrorBuffer, Redactor
from mealbot.importer.template import TemplateError
from mealbot.mealie.client import MealieClient, MealieError, version_is_tested
from mealbot.state import State
from mealbot.ui.plan_view import MakeListButton, PlanSession
from mealbot.ui.shopping_view import CheckSelect, ListButton

log = logging.getLogger(__name__)

COGS = ["mealbot.cogs.general", "mealbot.cogs.recipes", "mealbot.cogs.plan",
        "mealbot.cogs.shopping", "mealbot.cogs.staples", "mealbot.cogs.aisles"]


class ChannelTree(app_commands.CommandTree):
    """Only answer in the configured channel, and turn known errors into friendly replies."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        bot: MealBot = interaction.client  # type: ignore[assignment]
        channel_id = bot.settings.discord_channel_id
        if channel_id and interaction.channel_id != channel_id:
            await interaction.response.send_message(f"I only work in <#{channel_id}>.", ephemeral=True)
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        original = getattr(error, "original", error)
        if isinstance(original, MealieError):
            message = f"⚠️ Mealie said: {original}"
        elif isinstance(original, TemplateError):
            message = f"⚠️ {original}"
        elif isinstance(error, app_commands.CheckFailure):
            return
        else:
            log.exception("Command failed", exc_info=original)
            message = "⚠️ Something went wrong. Run `/diag` and I'll DM you the details."
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


class MealBot(commands.Bot):
    def __init__(self, settings: Settings):
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default(),
                         tree_cls=ChannelTree, help_command=None)
        self.settings = settings
        self.mealie = MealieClient(settings.mealie_url, settings.mealie_token)
        self.state = State(settings.db_path, settings.default_servings)
        self.plan_sessions: dict[int, PlanSession] = {}
        # newest posted message per Mealie list id: (channel id, message id). In memory only.
        self.list_messages: dict[str, tuple[int, int]] = {}
        self.started_at = time.monotonic()
        self.redact = Redactor([settings.discord_token, settings.mealie_token])
        self.error_buffer = ErrorBuffer(self.redact)
        logging.getLogger().addHandler(self.error_buffer)

    async def setup_hook(self) -> None:
        self.add_dynamic_items(CheckSelect, ListButton, MakeListButton)
        for cog in COGS:
            await self.load_extension(cog)
        guild = discord.Object(id=self.settings.discord_guild_id)
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        log.info("Synced %d commands to guild %s", len(synced), guild.id)
        try:
            version = (await self.mealie.about())["version"]
            me = await self.mealie.me()
            log.info("Connected to Mealie %s as %s (household %s)", version, me.get("username"),
                     me.get("householdSlug"))
            if not version_is_tested(version):
                log.warning("Mealie %s has not been tested with this version of mealbot", version)
        except MealieError as e:
            log.error("Cannot reach Mealie yet: %s", e)

    async def on_ready(self) -> None:
        log.info("Logged in as %s", self.user)

    async def close(self) -> None:
        logging.getLogger().removeHandler(self.error_buffer)
        await self.mealie.aclose()
        self.state.close()
        await super().close()
