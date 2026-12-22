"""The /plan week flow: pick days -> draft with swaps -> confirm to Mealie."""

from __future__ import annotations

import contextlib
import datetime as dt
import random
import re
from typing import TYPE_CHECKING

import discord

from mealbot.planner.generate import Candidate, find_misses, pick_for_day, pick_week_with_rules
from mealbot.planner.rules import Rule
from mealbot.planner.service import PlannedDinner, save_dinners
from mealbot.planner.week import DAY_NAMES, week_days
from mealbot.state import UserPrefs
from mealbot.ui.embeds import GREEN, plan_embed, recipe_url

if TYPE_CHECKING:
    from mealbot.bot import MealBot

SESSION_TIMEOUT = 30 * 60


def _clip(text: str, limit: int = 1024) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class PlanSession(discord.ui.View):
    """One user's in-progress weekly plan. Lives in memory until confirmed or timed out."""

    def __init__(self, bot: MealBot, user_id: int, start: dt.date, prefs: UserPrefs, candidates: list[Candidate],
                 group_slug: str, rules: list[Rule] | None = None):
        super().__init__(timeout=SESSION_TIMEOUT)
        self.bot = bot
        self.user_id = user_id
        self.start = start
        self.default_days = tuple(prefs.days)
        self.days: set[int] = set()  # the picker always opens with nothing selected
        self.servings = prefs.servings
        self.candidates = candidates
        self.group_slug = group_slug
        self.rules = rules or []
        self.stage = "days"
        self.picks: dict[int, Candidate | None] = {}
        self.day_servings: dict[int, int] = {}
        self.message: discord.Message | None = None
        self.rng = random.Random()
        self._build()

    # ---- rendering --------------------------------------------------------------------

    def embed(self) -> discord.Embed:
        dates = week_days(self.start)
        if self.stage == "days":
            chosen = ", ".join(DAY_NAMES[d] for d in sorted(self.days)) or "none"
            e = discord.Embed(
                title=f"Plan dinners for the week of {self.start:%a %b} {self.start.day}",
                description=f"Which days? Selected: **{chosen}**\nEach dinner serves **{self.servings}**.",
                colour=GREEN,
            )
            e.set_footer(text=f"{len(self.candidates)} saved recipes to pick from")
            return e
        rows = []
        for d in sorted(self.picks):
            c = self.picks[d]
            url = recipe_url(self.bot.settings.public_url, self.group_slug, c.slug) if c else None
            rows.append((dates[d], c.name if c else None, url, self.day_servings.get(d, self.servings)))
        title = "Draft dinner plan" if self.stage == "draft" else "Dinner plan"
        footer = ("🔁 swaps one day · /plan set changes a day to a recipe you choose"
                  if self.stage == "draft" else "Saved to Mealie")
        embed = plan_embed(self.start, rows, title_prefix=title, footer=footer)
        if self.stage == "draft" and self.rules:
            misses = find_misses(self.picks, self.rules, self.candidates)
            text = ("\n".join(f"• {m.text()}" for m in misses) if misses
                    else f"All {len(self.rules)} rule(s) met ✅")
            embed.add_field(name="Rules" if not misses else "Rules not met", value=_clip(text), inline=False)
        return embed

    def _build(self) -> None:
        self.clear_items()
        if self.stage == "days":
            for d in range(7):
                self.add_item(_DayToggle(d, d in self.days, row=0 if d < 5 else 1))
            self.add_item(_Action("generate", "Generate", discord.ButtonStyle.success, row=2,
                                  disabled=not self.days))
            if self.default_days:
                self.add_item(_Action("use_defaults", "Use default days", discord.ButtonStyle.secondary, row=2))
            self.add_item(_Action("save_days", "Save days as default", discord.ButtonStyle.secondary, row=2))
            self.add_item(_Action("cancel", "Cancel", discord.ButtonStyle.danger, row=2))
        elif self.stage == "draft":
            for i, d in enumerate(sorted(self.picks)):
                self.add_item(_Swap(d, row=0 if i < 5 else 1))
            self.add_item(_Action("confirm", "✅ Confirm", discord.ButtonStyle.success, row=2,
                                  disabled=not any(self.picks.values())))
            self.add_item(_Action("regenerate", "🎲 Regenerate all", discord.ButtonStyle.secondary, row=2))
            self.add_item(_Action("back", "Change days", discord.ButtonStyle.secondary, row=2))
            self.add_item(_Action("cancel", "Cancel", discord.ButtonStyle.danger, row=2))
        else:  # confirmed
            self.add_item(MakeListButton(self.start))

    async def refresh(self, interaction: discord.Interaction) -> None:
        self._build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    # ---- behaviour --------------------------------------------------------------------

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This plan belongs to someone else — start your own with "
                                                    "`/plan week`.", ephemeral=True)
            return False
        return True

    def generate(self) -> None:
        self.picks, _ = pick_week_with_rules(self.candidates, sorted(self.days), self.rules, self.rng)
        self.stage = "draft"

    def swap(self, day: int) -> None:
        others = {d: c for d, c in self.picks.items() if d != day}
        current = self.picks[day]
        if current:
            others_ids = {c.id for c in others.values() if c} | {current.id}  # swapping must change the recipe
        else:
            others_ids = {c.id for c in others.values() if c}
        pool = [c for c in self.candidates if c.id not in others_ids]
        self.picks[day] = pick_for_day(pool, others, day, self.rules, self.rng) or current

    def set_day(self, day: int, candidate: Candidate | None, servings: int | None) -> None:
        if candidate is not None:
            self.picks[day] = candidate
            self.days.add(day)
        if servings is not None:
            self.day_servings[day] = servings

    async def confirm(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        dates = week_days(self.start)
        planned = [
            PlannedDinner(dates[d], c.id, c.slug, c.name, c.servings, self.day_servings.get(d, self.servings))
            for d, c in self.picks.items() if c
        ]
        await save_dinners(self.bot.mealie, planned)
        self.stage = "confirmed"
        self.bot.plan_sessions.pop(self.user_id, None)
        self._build()
        self.stop()
        await interaction.edit_original_response(embed=self.embed(), view=self)

    async def on_timeout(self) -> None:
        if self.bot.plan_sessions.get(self.user_id) is self:
            self.bot.plan_sessions.pop(self.user_id, None)
        if self.message and self.stage != "confirmed":
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(content="⌛ This draft expired — run `/plan week` again.", view=None)


class _DayToggle(discord.ui.Button["PlanSession"]):
    def __init__(self, day: int, on: bool, row: int):
        super().__init__(label=DAY_NAMES[day], row=row,
                         style=discord.ButtonStyle.primary if on else discord.ButtonStyle.secondary)
        self.day = day

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        view.days.symmetric_difference_update({self.day})
        await view.refresh(interaction)


class _Swap(discord.ui.Button["PlanSession"]):
    def __init__(self, day: int, row: int):
        super().__init__(label=f"🔁 {DAY_NAMES[day]}", style=discord.ButtonStyle.secondary, row=row)
        self.day = day

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.swap(self.day)
        await self.view.refresh(interaction)


class _Action(discord.ui.Button["PlanSession"]):
    def __init__(self, action: str, label: str, style: discord.ButtonStyle, row: int, disabled: bool = False):
        super().__init__(label=label, style=style, row=row, disabled=disabled)
        self.action = action

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if self.action in ("generate", "regenerate"):
            view.generate()
        elif self.action == "use_defaults":
            view.days = set(view.default_days)
        elif self.action == "back":
            view.stage = "days"
        elif self.action == "save_days":
            prefs = view.bot.state.prefs(view.user_id)
            prefs.days = tuple(sorted(view.days))
            view.bot.state.save_prefs(view.user_id, prefs)
            view.default_days = prefs.days
            await view.refresh(interaction)
            await interaction.followup.send("Saved these days as your default.", ephemeral=True)
            return
        elif self.action == "cancel":
            view.bot.plan_sessions.pop(view.user_id, None)
            view.stop()
            await interaction.response.edit_message(content="Plan cancelled.", embed=None, view=None)
            return
        elif self.action == "confirm":
            await view.confirm(interaction)
            return
        await view.refresh(interaction)


class MakeListButton(discord.ui.DynamicItem[discord.ui.Button], template=r"planlist:(?P<start>\d{4}-\d{2}-\d{2})"):
    """'Make shopping list' on a confirmed plan. Persistent across restarts."""

    def __init__(self, start: dt.date):
        super().__init__(discord.ui.Button(label="🛒 Make shopping list", style=discord.ButtonStyle.primary,
                                           custom_id=f"planlist:{start.isoformat()}"))
        self.start = start

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(dt.date.fromisoformat(match["start"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        from mealbot.cogs.shopping import send_list_for_week

        await interaction.response.defer(thinking=True)
        await send_list_for_week(interaction, self.start, rebuild=False)

