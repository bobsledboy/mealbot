from __future__ import annotations

import datetime as dt
import re

import discord
from discord import app_commands
from discord.ext import commands

from mealbot.cogs.common import (
    DAY_CHOICES,
    WEEK_CHOICES,
    bot_of,
    group_slug,
    recipe_autocomplete,
    resolve_week,
    today,
)
from mealbot.planner.generate import Candidate
from mealbot.planner.rules import Rule, norm_tag
from mealbot.planner.service import (
    PlannedDinner,
    dinners,
    load_candidates,
    recipe_servings,
    save_dinners,
    servings_of,
)
from mealbot.planner.week import DAY_NAMES, next_plan_week, week_days
from mealbot.ui.embeds import plan_embed, recipe_url
from mealbot.ui.plan_view import MakeListButton, PlanSession


def parse_days(text: str) -> tuple[int, ...]:
    """'sun, tue, thu' / 'weekdays' / 'all' -> day indexes (0 = Sunday)."""
    text = text.strip().lower()
    if text in ("all", "every day", "everyday"):
        return tuple(range(7))
    if text == "weekdays":
        return (1, 2, 3, 4, 5)
    if text == "weekends":
        return (0, 6)
    days = set()
    for part in re.split(r"[\s,]+", text):
        if not part:
            continue
        match = [i for i, n in enumerate(DAY_NAMES) if part[:3] == n.lower()]
        if not match:
            raise ValueError(part)
        days.add(match[0])
    return tuple(sorted(days))


RULE_KINDS = [
    app_commands.Choice(name="exactly", value="exactly"),
    app_commands.Choice(name="at least", value="at least"),
    app_commands.Choice(name="at most", value="at most"),
    app_commands.Choice(name="never (none)", value="never"),
]


def build_rule(tag: str, kind: str, count: int, days: tuple[int, ...]) -> Rule:
    tag = norm_tag(tag)
    if kind == "never":
        return Rule(tag, 0, 0, days)
    if kind == "exactly":
        return Rule(tag, count, count, days)
    if kind == "at least":
        return Rule(tag, count, None, days)
    return Rule(tag, 0, count, days)


async def tag_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    try:
        tags = await bot_of(interaction).mealie.all_tags()
    except Exception:  # autocomplete must never raise
        return []
    names = sorted(t["name"] for t in tags)
    return [app_commands.Choice(name=n, value=n) for n in names if current.lower() in n.lower()][:25]


async def rule_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    rules = bot_of(interaction).state.rules(interaction.user.id)
    return [app_commands.Choice(name=r.describe()[:100], value=str(r.id)) for r in rules
            if current.lower() in r.describe().lower()][:25]


class Plan(commands.GroupCog, group_name="plan", group_description="Weekly dinner plans"):
    @app_commands.command(description="Plan this coming week's dinners")
    @app_commands.describe(week="Which week (default: the coming Sunday-Saturday)")
    @app_commands.choices(week=WEEK_CHOICES)
    async def week(self, interaction: discord.Interaction, week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        start = next_plan_week(today()) if week is None else await resolve_week(bot, week)
        candidates = await load_candidates(bot.mealie, today(), bot.settings.recent_days)
        if not candidates:
            await interaction.followup.send("There are no saved recipes yet. Add some with `/recipe import` or "
                                            "`/recipe paste` first.")
            return
        if old := bot.plan_sessions.pop(interaction.user.id, None):
            old.stop()
        session = PlanSession(bot, interaction.user.id, start, bot.state.prefs(interaction.user.id), candidates,
                              await group_slug(bot),
                              bot.state.rules(interaction.user.id))
        existing = await dinners(bot.mealie, start)
        content = (f"Note: {len(existing)} dinner(s) are already planned that week. Confirming replaces the "
                   "ones on the days you pick." if existing else None)
        session.message = await interaction.followup.send(content=content, embed=session.embed(), view=session,
                                                           wait=True)
        bot.plan_sessions[interaction.user.id] = session

    @app_commands.command(description="Show the dinner plan")
    @app_commands.choices(week=WEEK_CHOICES)
    async def show(self, interaction: discord.Interaction, week: app_commands.Choice[str] | None = None) -> None:
        await interaction.response.defer(thinking=True)
        bot = bot_of(interaction)
        start = await resolve_week(bot, week)
        entries = await dinners(bot.mealie, start)
        gslug = await group_slug(bot)
        rows = []
        for e in entries:
            recipe = e.get("recipe") or {}
            url = recipe_url(bot.settings.public_url, gslug, recipe["slug"]) if recipe.get("slug") else None
            rows.append((dt.date.fromisoformat(e["date"]), recipe.get("name") or e.get("title"), url, servings_of(e)))
        view = discord.ui.View(timeout=None)
        if entries:
            view.add_item(MakeListButton(start))
        await interaction.followup.send(embed=plan_embed(start, rows), view=view)

    @app_commands.command(name="set", description="Put a specific recipe and/or servings on a day")
    @app_commands.autocomplete(recipe=recipe_autocomplete)
    @app_commands.choices(day=DAY_CHOICES, week=WEEK_CHOICES)
    @app_commands.describe(recipe="Leave empty to keep the planned recipe", servings="How many it should serve",
                           week="Ignored while you have a draft open")
    async def set_(self, interaction: discord.Interaction, day: app_commands.Choice[int], recipe: str | None = None,
                   servings: app_commands.Range[int, 1, 50] | None = None,
                   week: app_commands.Choice[str] | None = None) -> None:
        if recipe is None and servings is None:
            await interaction.response.send_message("Give a recipe, servings, or both.", ephemeral=True)
            return
        await interaction.response.defer(thinking=True, ephemeral=True)
        bot = bot_of(interaction)
        candidate = None
        if recipe:
            r = await bot.mealie.get_recipe(recipe)
            candidate = Candidate(r["id"], r["slug"], r["name"], recipe_servings(r))

        session = bot.plan_sessions.get(interaction.user.id)
        if session and session.stage == "draft" and not session.is_finished():
            if candidate is None and day.value not in session.picks:
                await interaction.followup.send(f"{day.name} isn't in your draft — give a recipe to add it.")
                return
            session.set_day(day.value, candidate, servings)
            session._build()
            if session.message:
                await session.message.edit(embed=session.embed(), view=session)
            await interaction.followup.send(f"Updated {day.name} in your draft.")
            return

        start = await resolve_week(bot, week)
        date = week_days(start)[day.value]
        current = next((e for e in await dinners(bot.mealie, start) if e["date"] == date.isoformat()), None)
        if candidate is None:
            if not current or not current.get("recipe"):
                await interaction.followup.send(f"Nothing is planned on {day.name} {date:%b %d} — give a recipe.")
                return
            r = current["recipe"]
            candidate = Candidate(r["id"], r["slug"], r["name"], recipe_servings(r))
        target = servings or (servings_of(current) if current and current.get("recipeId") == candidate.id else None)
        target = target or bot.state.prefs(interaction.user.id).servings
        await save_dinners(bot.mealie, [PlannedDinner(date, candidate.id, candidate.slug, candidate.name,
                                                      candidate.servings, target)])
        await interaction.followup.send(
            f"{day.name} {date:%b %d}: **{candidate.name}**, serves {target}. "
            "If you've already made that week's shopping list, run `/list make rebuild:True` to update it.")

    @app_commands.command(description="Remove all planned dinners for a week")
    @app_commands.choices(week=WEEK_CHOICES)
    async def clear(self, interaction: discord.Interaction, week: app_commands.Choice[str] | None = None) -> None:
        bot = bot_of(interaction)
        start = await resolve_week(bot, week)
        entries = await dinners(bot.mealie, start)
        if not entries:
            await interaction.response.send_message("Nothing is planned that week.", ephemeral=True)
            return
        view = ConfirmClear([e["id"] for e in entries])
        await interaction.response.send_message(
            f"Remove {len(entries)} dinner(s) from the week of {start:%b %d}?", view=view, ephemeral=True)

    @app_commands.command(description="Show or change your default days and servings")
    @app_commands.describe(days="e.g. 'sun, tue, thu', 'weekdays' or 'all'", servings="Default servings per dinner")
    async def defaults(self, interaction: discord.Interaction, days: str | None = None,
                       servings: app_commands.Range[int, 1, 50] | None = None) -> None:
        bot = bot_of(interaction)
        prefs = bot.state.prefs(interaction.user.id)
        if days is not None:
            try:
                prefs.days = parse_days(days)
            except ValueError as e:
                await interaction.response.send_message(f"I don't know the day “{e}”.", ephemeral=True)
                return
        if servings is not None:
            prefs.servings = servings
        if days is not None or servings is not None:
            bot.state.save_prefs(interaction.user.id, prefs)
        day_text = ", ".join(DAY_NAMES[d] for d in prefs.days) or "none"
        await interaction.response.send_message(
            f"Default days: **{day_text}** · Default servings: **{prefs.servings}**", ephemeral=True)

    @app_commands.command(name="rules", description="Show your plan rules (e.g. one fish night a week)")
    async def rules(self, interaction: discord.Interaction) -> None:
        rules = bot_of(interaction).state.rules(interaction.user.id)
        if not rules:
            text = ("You have no plan rules, so plans are picked at random. Add one with `/plan rule-add`, e.g. "
                    "tag `fish`, exactly 1.")
        else:
            text = ("**Your plan rules** (applied by `/plan week`; tags are the ones on your Mealie recipes)\n"
                    + "\n".join(f"• {r.describe()}" for r in rules)
                    + "\nRemove one with `/plan rule-remove`.")
        await interaction.response.send_message(text, ephemeral=True)

    @app_commands.command(name="rule-add", description="Add a plan rule, e.g. exactly 1 dinner tagged fish")
    @app_commands.autocomplete(tag=tag_autocomplete)
    @app_commands.choices(kind=RULE_KINDS)
    @app_commands.describe(tag="A Mealie tag, e.g. fish or slow", kind="How many dinners a week",
                           count="The number (ignored for 'never'; default 1)",
                           days="Only count these days, e.g. 'weekdays' or 'sat, sun' (default: every day)")
    async def rule_add(self, interaction: discord.Interaction, tag: str, kind: app_commands.Choice[str],
                       count: app_commands.Range[int, 0, 7] = 1, days: str = "all") -> None:
        try:
            day_set = parse_days(days)
        except ValueError as e:
            await interaction.response.send_message(f"I don't know the day “{e}”.", ephemeral=True)
            return
        if not day_set:
            await interaction.response.send_message("Pick at least one day.", ephemeral=True)
            return
        bot = bot_of(interaction)
        rule = bot.state.add_rule(interaction.user.id, build_rule(tag, kind.value, count, day_set))
        known = {norm_tag(t["name"]) for t in await bot.mealie.all_tags()}
        note = "" if rule.tag in known else (f"\n⚠️ No tag called “{rule.tag}” exists in Mealie yet, so no recipe "
                                             "matches until you tag some.")
        await interaction.response.send_message(f"Added: **{rule.describe()}**{note}", ephemeral=True)

    @app_commands.command(name="rule-remove", description="Remove a plan rule")
    @app_commands.autocomplete(rule=rule_autocomplete)
    async def rule_remove(self, interaction: discord.Interaction, rule: str) -> None:
        ok = rule.isdigit() and bot_of(interaction).state.remove_rule(interaction.user.id, int(rule))
        await interaction.response.send_message("Removed." if ok else "I couldn't find that rule.", ephemeral=True)


class ConfirmClear(discord.ui.View):
    def __init__(self, entry_ids: list[int]):
        super().__init__(timeout=120)
        self.entry_ids = entry_ids

    @discord.ui.button(label="Remove", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        for entry_id in self.entry_ids:
            await bot_of(interaction).mealie.delete_mealplan(entry_id)
        await interaction.response.edit_message(content="Plan cleared.", view=None)

    @discord.ui.button(label="Keep it", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.edit_message(content="Nothing changed.", view=None)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Plan())

