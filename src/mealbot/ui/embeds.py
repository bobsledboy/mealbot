"""Discord message builders."""

from __future__ import annotations

import datetime as dt
import io

import discord

from mealbot.planner.week import DAY_NAMES, day_index, fmt_week

GREEN = discord.Colour.from_rgb(67, 160, 71)
MAX_FIELD = 1024


def recipe_url(public_url: str, group_slug: str, slug: str) -> str:
    return f"{public_url}/g/{group_slug}/r/{slug}"


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def stars(rating: float | None) -> str:
    if not rating:
        return "not rated"
    full = round(rating)
    return "★" * full + "☆" * (5 - full)


def _time(recipe: dict) -> str | None:
    if recipe.get("totalTime"):
        return recipe["totalTime"]
    parts = [f"prep {recipe['prepTime']}" if recipe.get("prepTime") else "",
             f"cook {recipe['performTime']}" if recipe.get("performTime") else ""]
    return ", ".join(p for p in parts if p) or None


def recipe_embed(
    recipe: dict,
    url: str,
    *,
    rating: float | None = None,
    last_made: dt.datetime | None = None,
    full: bool = True,
) -> discord.Embed:
    embed = discord.Embed(title=_clip(recipe["name"], 256), url=url, colour=GREEN)
    if recipe.get("description"):
        embed.description = _clip(recipe["description"], 400)
    servings = recipe.get("recipeServings")
    if servings:
        embed.add_field(name="Serves", value=f"{servings:g}")
    if t := _time(recipe):
        embed.add_field(name="Time", value=t)
    embed.add_field(name="Rating", value=stars(rating if rating is not None else recipe.get("rating")))
    if last_made:
        embed.add_field(name="Last made", value=discord.utils.format_dt(last_made, "D"))
    if tags := recipe.get("tags"):
        embed.add_field(name="Tags", value=", ".join(t["name"] for t in tags), inline=False)
    if full:
        lines = []
        for ing in recipe.get("recipeIngredient") or []:
            if ing.get("title"):
                lines.append(f"**{ing['title']}**")
            lines.append(f"• {ing.get('display') or ing.get('note') or ''}")
        if lines:
            embed.add_field(name="Ingredients", value=_clip("\n".join(lines), MAX_FIELD), inline=False)
        for note in recipe.get("notes") or []:
            if note.get("text"):
                embed.add_field(name=_clip(note.get("title") or "Note", 256),
                                value=_clip(note["text"], MAX_FIELD), inline=False)
    if recipe.get("orgURL"):
        embed.set_footer(text=_clip(f"Source: {recipe['orgURL']}", 2048))
    return embed


def attach_image(embed: discord.Embed, image: bytes | None) -> list[discord.File]:
    """Recipe photos come from Mealie (usually not reachable by Discord), so upload them."""
    if not image:
        return []
    embed.set_thumbnail(url="attachment://recipe.webp")
    return [discord.File(io.BytesIO(image), filename="recipe.webp")]


def plan_embed(
    start: dt.date,
    rows: list[tuple[dt.date, str | None, str | None, int | None]],
    *,
    title_prefix: str = "Dinner plan",
    footer: str | None = None,
) -> discord.Embed:
    """rows: (date, recipe name, recipe url, servings)."""
    lines = []
    for day, name, url, servings in sorted(rows, key=lambda r: r[0]):
        label = f"**{DAY_NAMES[day_index(day)]}** {day:%b} {day.day}"
        if not name:
            lines.append(f"{label} — *no recipe available*")
            continue
        recipe = f"[{name}]({url})" if url else name
        lines.append(f"{label} — {recipe}" + (f" · serves {servings}" if servings else ""))
    embed = discord.Embed(
        title=f"{title_prefix}: {fmt_week(start)}",
        description="\n".join(lines) or "*Nothing planned.*",
        colour=GREEN,
    )
    if footer:
        embed.set_footer(text=footer)
    return embed
