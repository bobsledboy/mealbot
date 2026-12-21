"""Diagnostics: secret redaction, a ring buffer of recent errors, and the /diag report.

Nothing here gives anyone remote access. The report is plain text, sent to the user by DM,
that they can copy and paste into a chat with a developer or an assistant.
"""

from __future__ import annotations

import collections
import contextlib
import datetime as dt
import logging
import os
import platform
import re
import time
import traceback
from dataclasses import dataclass
from importlib import metadata
from typing import TYPE_CHECKING

import discord

from mealbot.mealie.client import MealieError, version_is_tested

if TYPE_CHECKING:
    from mealbot.bot import MealBot

REDACTED = "[redacted]"
# Discord bot tokens look like <base64 id>.<6 chars>.<27+ chars>.
_DISCORD_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{5,8}\.[A-Za-z0-9_-]{20,}")
_BEARER = re.compile(r"(?i)\b(bearer|token|authorization)(\s*[:=]?\s*)[A-Za-z0-9._~+/=-]{8,}")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_URL_CREDS = re.compile(r"(://)[^/\s:@]+:[^/\s@]+@")


class Redactor:
    """Strips known secret values and anything shaped like a token from text."""

    def __init__(self, secrets: list[str] | None = None):
        # Longest first so a secret that contains another is replaced whole.
        self._secrets = sorted({s for s in (secrets or []) if s and len(s) >= 6}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, REDACTED)
        text = _URL_CREDS.sub(rf"\1{REDACTED}@", text)
        text = _JWT.sub(REDACTED, text)
        text = _DISCORD_TOKEN.sub(REDACTED, text)
        return _BEARER.sub(rf"\1\2{REDACTED}", text)


@dataclass
class ErrorEntry:
    when: dt.datetime
    level: str
    logger: str
    text: str  # message plus traceback, already redacted


class ErrorBuffer(logging.Handler):
    """Keeps the last few WARNING+ records (with tracebacks), redacted, for /diag."""

    def __init__(self, redact: Redactor, size: int = 50):
        super().__init__(level=logging.WARNING)
        self.redact = redact
        self.entries: collections.deque[ErrorEntry] = collections.deque(maxlen=size)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
            if record.exc_info:
                text += "\n" + "".join(traceback.format_exception(*record.exc_info)).rstrip()
            elif record.exc_text:
                text += "\n" + record.exc_text
            entry = ErrorEntry(dt.datetime.fromtimestamp(record.created, dt.UTC), record.levelname,
                               record.name, self.redact(text))
        except Exception:  # a logging handler must never raise
            self.handleError(record)
            return
        self.entries.append(entry)


def mealbot_version() -> str:
    version = "unknown"
    with contextlib.suppress(metadata.PackageNotFoundError):
        version = metadata.version("mealbot")
    revision = os.environ.get("MEALBOT_REVISION")  # optionally set at image build time
    return f"{version} ({revision[:12]})" if revision else version


def _fmt_delta(seconds: float) -> str:
    seconds = int(seconds)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    return (f"{days}d " if days else "") + f"{hours}h {minutes}m"


async def build_report(bot: MealBot, max_errors: int = 5) -> str:
    s = bot.settings
    lines = ["mealbot diagnostics", f"time: {dt.datetime.now(dt.UTC):%Y-%m-%d %H:%M:%S} UTC"]

    lines += ["", "## Bot",
              f"mealbot: {mealbot_version()}",
              f"uptime: {_fmt_delta(time.monotonic() - bot.started_at)}",
              f"python: {platform.python_version()} · discord.py {discord.__version__}",
              f"gateway latency: {bot.latency * 1000:.0f} ms" if bot.is_ready() else "gateway: not ready"]

    lines += ["", "## Mealie"]
    started = time.monotonic()
    try:
        about = await bot.mealie.about()
        took = (time.monotonic() - started) * 1000
        version = about.get("version", "?")
        lines.append(f"reachable: yes ({took:.0f} ms)")
        lines.append(f"version: {version} ({'tested' if version_is_tested(version) else 'NOT a tested version'})")
        try:
            me = await bot.mealie.me()
            household = me.get("householdSlug") or me.get("household")
            lines.append(f"token user: {me.get('username')} · household: {household}")
        except MealieError as e:
            lines.append(f"token check: FAILED ({e})")
    except MealieError as e:
        lines.append(f"reachable: NO ({e})")

    lines += ["", "## Config (secrets hidden)"]
    lines.append(f"discord token: {'set' if s.discord_token else 'MISSING'} ({len(s.discord_token)} chars)")
    lines.append(f"mealie token: {'set' if s.mealie_token else 'MISSING'} ({len(s.mealie_token)} chars)")
    lines.append(f"mealie url: {_strip_creds(s.mealie_url)}")
    lines.append(f"mealie public url: {_strip_creds(s.public_url)}"
                 f"{'' if s.mealie_public_url else ' (defaulted to mealie url)'}")
    guild = bot.get_guild(s.discord_guild_id)
    lines.append(f"guild: {s.discord_guild_id} ({'found: ' + guild.name if guild else 'NOT visible to the bot'})")
    lines.append(f"command channel: {_channel_line(bot, s.discord_channel_id, 'unset, any channel works')}")
    lines.append(f"data dir: {s.data_dir} (writable: {'yes' if os.access(s.data_dir, os.W_OK) else 'NO'}, "
                 f"db: {'present' if s.db_path.exists() else 'missing'})")
    lines.append(f"servings: {s.default_servings} · recent days: {s.recent_days} · log level: {s.log_level}")
    lines.append(f"TZ: {os.environ.get('TZ', 'unset (UTC)')}")

    entries = list(bot.error_buffer.entries)
    lines += ["", f"## Recent errors ({len(entries)} kept, showing {min(max_errors, len(entries))})"]
    if not entries:
        lines.append("none since the bot started")
    for entry in entries[-max_errors:]:
        lines += [f"[{entry.when:%m-%d %H:%M:%S} {entry.level} {entry.logger}]", _tail(entry.text, 1500)]
    return bot.redact("\n".join(lines))


def _strip_creds(url: str) -> str:
    return _URL_CREDS.sub(rf"\1{REDACTED}@", url)


def _channel_line(bot: MealBot, channel_id: int, unset: str) -> str:
    if not channel_id:
        return unset
    channel = bot.get_channel(channel_id)
    if channel is None:
        return f"{channel_id} (NOT visible to the bot)"
    line = f"{channel_id} (#{getattr(channel, 'name', '?')}"
    guild = getattr(channel, "guild", None)
    if guild is not None:
        perms = channel.permissions_for(guild.me)
        missing = [n for n in ("view_channel", "send_messages") if not getattr(perms, n)]
        line += f", missing permissions: {', '.join(missing)}" if missing else ", can send"
    return line + ")"


def _tail(text: str, limit: int) -> str:
    return text if len(text) <= limit else "…" + text[-limit:]
