from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, read from environment variables (or a .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    discord_token: str
    discord_guild_id: int
    # The bot only answers commands in this channel. 0 = any channel in the guild.
    discord_channel_id: int = 0

    # How the bot reaches Mealie (e.g. http://mealie:9000 on the same Docker network).
    mealie_url: str
    mealie_token: str
    # The address you open Mealie at in a browser, used for links in Discord.
    # Defaults to mealie_url.
    mealie_public_url: str | None = None

    data_dir: Path = Path("/data")
    default_servings: int = Field(default=4, ge=1, le=50)
    # Recipes made or planned within this many days are picked last.
    recent_days: int = Field(default=14, ge=0)
    log_level: str = "INFO"

    @property
    def public_url(self) -> str:
        return (self.mealie_public_url or self.mealie_url).rstrip("/")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mealbot.db"
