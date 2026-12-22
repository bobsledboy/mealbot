"""The interactive shopping-list message.

Stateless: every component's custom_id carries the Mealie list id and page, so the
buttons keep working after the bot restarts. Mealie is re-read on every interaction,
which also picks up changes made in the Mealie app.
"""

from __future__ import annotations

import logging
import math
import re
from typing import TYPE_CHECKING

import discord

from mealbot.shopping import sorted_items, split_items, with_aisles
from mealbot.ui.embeds import GREEN

if TYPE_CHECKING:
    from mealbot.bot import MealBot

log = logging.getLogger(__name__)

PAGE_SIZE = 25  # Discord's limit for options in one select menu
_ID = r"(?P<list_id>[0-9a-f-]{36})"


def _pages(n: int) -> int:
    return max(1, math.ceil(n / PAGE_SIZE))


def render(sl: dict, page: int) -> tuple[discord.Embed, discord.ui.View]:
    items = sorted_items(sl)
    pages = _pages(len(items))
    page = min(max(page, 0), pages - 1)
    chunk = items[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
    done = sum(1 for i in items if i.get("checked"))

    lines = []
    current_label = None
    some_labelled = any(i.get("label") for i in items)
    for item in chunk:
        label = (item.get("label") or {}).get("name") or ("Other" if some_labelled else None)
        if label and label != current_label and not item.get("checked"):
            lines.append(f"__{label}__")
            current_label = label
        text = item.get("display") or item.get("note") or "?"
        lines.append(f"~~{text}~~" if item.get("checked") else f"☐ {text}")

    embed = discord.Embed(
        title=f"🛒 {sl['name']}",
        description="\n".join(lines) or "*The list is empty.*",
        colour=GREEN,
    )
    footer = f"{done}/{len(items)} checked"
    if pages > 1:
        footer += f" · page {page + 1}/{pages}"
    embed.set_footer(text=footer + " · tick items in the menu below")

    view = discord.ui.View(timeout=None)
    list_id = sl["id"]
    if chunk:
        view.add_item(CheckSelect(list_id, page, chunk))
    if pages > 1:
        view.add_item(ListButton(list_id, page, "prev", disabled=page == 0))
        view.add_item(ListButton(list_id, page, "next", disabled=page >= pages - 1))
    view.add_item(ListButton(list_id, page, "add"))
    view.add_item(ListButton(list_id, page, "refresh"))
    view.add_item(ListButton(list_id, page, "clear", disabled=done == 0))
    return embed, view


async def track(bot: MealBot, list_id: str, message: discord.Message | discord.WebhookMessage) -> None:
    """Remember the newest posted message for a list and bring the previous one up to date."""
    old = bot.list_messages.get(list_id)
    bot.list_messages[list_id] = (message.channel.id, message.id)
    if old and old[1] != message.id:
        await _refresh_message(bot, list_id, old)


async def _refresh_message(bot: MealBot, list_id: str, ref: tuple[int, int]) -> None:
    try:
        sl = await with_aisles(bot.mealie, await bot.mealie.get_shopping_list(list_id))
        embed, view = render(sl, 0)
        await bot.get_partial_messageable(ref[0]).get_partial_message(ref[1]).edit(embed=embed, view=view)
    except Exception:  # message deleted, or Mealie hiccup: not worth failing the user's action
        log.debug("Could not refresh list message", exc_info=True)


async def _sync_others(bot: MealBot, list_id: str, current_id: int | None) -> None:
    """Someone changed the list: refresh the tracked message too, if it isn't the one just edited."""
    ref = bot.list_messages.get(list_id)
    if ref and ref[1] != current_id:
        await _refresh_message(bot, list_id, ref)


async def _rerender(interaction: discord.Interaction, list_id: str, page: int) -> None:
    bot: MealBot = interaction.client  # type: ignore[assignment]
    sl = await with_aisles(bot.mealie, await bot.mealie.get_shopping_list(list_id))
    embed, view = render(sl, page)
    await interaction.edit_original_response(embed=embed, view=view)
    msg = interaction.message
    await _sync_others(bot, list_id, msg.id if msg else None)


class CheckSelect(discord.ui.DynamicItem[discord.ui.Select], template=rf"list:{_ID}:(?P<page>\d+):sel"):
    def __init__(self, list_id: str, page: int, chunk: list[dict] | None = None):
        options = [
            discord.SelectOption(
                label=(item.get("display") or item.get("note") or "?")[:100],
                value=item["id"],
                default=bool(item.get("checked")),
            )
            for item in chunk or []
        ]
        select = discord.ui.Select(
            custom_id=f"list:{list_id}:{page}:sel",
            placeholder="Tick what's in the cart…",
            min_values=0,
            max_values=max(1, len(options)),
            options=options or [discord.SelectOption(label="-", value="-")],
        )
        super().__init__(select)
        self.list_id = list_id
        self.page = page
        self.shown: set[str] = {opt.value for opt in options}
        self.drawn: set[str] | None = {opt.value for opt in options if opt.default}

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Select, match: re.Match):
        inst = cls(match["list_id"], int(match["page"]))
        # The options as they were drawn on the message, i.e. what the user could see.
        opts = [opt for opt in getattr(item, "options", []) if opt.value != "-"]
        inst.shown = {opt.value for opt in opts}
        inst.drawn = {opt.value for opt in opts if opt.default}
        return inst

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        bot: MealBot = interaction.client  # type: ignore[assignment]
        selected = set(interaction.data.get("values", []))  # type: ignore[union-attr]
        sl = await bot.mealie.get_shopping_list(self.list_id)
        items = sorted_items(sl)
        chunk = items[self.page * PAGE_SIZE : (self.page + 1) * PAGE_SIZE]
        # Only items that were on this page when the message was drawn are affected.
        shown = self.shown or {i["id"] for i in chunk}
        # What the message showed as ticked when this user last saw it. Only items whose state the
        # user actually changed from that are touched, so a stale message can't undo what someone
        # else (or the Mealie app) ticked in the meantime.
        drawn = self.drawn if self.drawn is not None else {i["id"] for i in chunk if i.get("checked")}
        changed = []
        for item in items:
            if item["id"] in shown:
                want = item["id"] in selected
                if want != (item["id"] in drawn) and bool(item.get("checked")) != want:
                    item["checked"] = want
                    changed.append(item)
        await bot.mealie.update_list_items(changed)
        await _rerender(interaction, self.list_id, self.page)


_LABELS = {"prev": ("◀", discord.ButtonStyle.secondary), "next": ("▶", discord.ButtonStyle.secondary),
           "add": ("➕ Add item", discord.ButtonStyle.primary),
           "refresh": ("🔄 Refresh", discord.ButtonStyle.secondary),
           "clear": ("Remove checked", discord.ButtonStyle.danger)}


class ListButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=rf"list:{_ID}:(?P<page>\d+):(?P<action>prev|next|add|refresh|clear)"):
    def __init__(self, list_id: str, page: int, action: str, disabled: bool = False):
        label, style = _LABELS[action]
        super().__init__(discord.ui.Button(label=label, style=style, disabled=disabled,
                                           custom_id=f"list:{list_id}:{page}:{action}"))
        self.list_id, self.page, self.action = list_id, page, action

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(match["list_id"], int(match["page"]), match["action"])

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.action == "add":
            await interaction.response.send_modal(AddItemModal(self.list_id, self.page))
            return
        await interaction.response.defer()
        bot: MealBot = interaction.client  # type: ignore[assignment]
        page = self.page
        if self.action == "prev":
            page -= 1
        elif self.action == "next":
            page += 1
        elif self.action == "clear":
            sl = await bot.mealie.get_shopping_list(self.list_id)
            await bot.mealie.delete_list_items([i["id"] for i in sl.get("listItems") or [] if i.get("checked")])
        await _rerender(interaction, self.list_id, page)


class AddItemModal(discord.ui.Modal, title="Add to the shopping list"):
    items = discord.ui.TextInput(label="Items (separate with commas or new lines)", placeholder="milk, bin bags",
                                 style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, list_id: str, page: int):
        super().__init__()
        self.list_id, self.page = list_id, page

    async def on_submit(self, interaction: discord.Interaction) -> None:
        bot: MealBot = interaction.client  # type: ignore[assignment]
        await interaction.response.defer()
        notes = split_items(self.items.value)
        await bot.mealie.add_list_items(self.list_id, notes)
        sl = await bot.mealie.get_shopping_list(self.list_id)
        embed, view = render(sl, self.page)
        await interaction.edit_original_response(embed=embed, view=view)
        msg = interaction.message
        await _sync_others(bot, self.list_id, msg.id if msg else None)
        if notes:
            await interaction.followup.send(f"{interaction.user.display_name} added: {', '.join(notes)}")
