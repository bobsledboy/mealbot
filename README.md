# mealbot

A Discord bot for a self-hosted [Mealie](https://mealie.io): import recipes, plan the week's dinners and tick off the shopping list from a Discord channel. It uses slash commands only and no AI.

Mealie stores everything: recipes, ratings, notes, meal plans, shopping lists and staples. You can still browse it all in Mealie's web UI. The bot keeps only your default days and servings.

## What it does

| Command | |
|---|---|
| `/recipe import url` | Scrape a recipe page into Mealie and structure its ingredients |
| `/recipe paste [file]` | Add a recipe from text: the simple template (see `/help paste`) or schema.org JSON |
| `/recipe search` · `show` · `rate` · `note` · `made` · `tag` · `delete` | Manage recipes |
| `/recipe metric [name]` | Convert a recipe (or all saved recipes) to metric. Imports offer this automatically |
| `/plan week` | Pick days (or use your saved defaults), get a draft, 🔁 swap days, confirm into Mealie |
| `/plan show` · `set` · `clear` · `defaults` | View or adjust the plan; set your default days and servings |
| `/plan rules` · `rule-add` · `rule-remove` | Optional rules by Mealie tag, e.g. exactly 1 `fish` night a week, or never `slow` on weekdays. A rule that can't be met is reported, not fatal |
| `/list make [rebuild]` | Build the week's shopping list from the plan (scaled, merged, staples skipped) |
| `/list show` · `add items` · `add-recipe` · `remove-recipe` · `clear-checked` | Shopping list, grouped by aisle; add your own items; tick items in the message's menu. Everyone in the channel shares one list |
| `/aisle set food aisle` · `fill` | Fix which supermarket aisle a food is in (lists group by aisle, guessed automatically) |
| `/staples add` · `remove` · `list` | Foods you always have, which are left off lists |
| `/help` · `/status` · `/diag` | Help, connection check, and a DMed diagnostic report |

Plans pick from saved recipes only. They avoid repeats within the week, use recipes made or planned in the last 14 days only after fresh ones run out, and slightly favour higher ratings.

## Running it

See **[docs/unraid.md](docs/unraid.md)** for the full Unraid walkthrough. In short:

1. Run Mealie and mealbot with [`compose.yaml`](compose.yaml) (Compose Manager plugin), or with the Mealie template in [`docs/unraid.md`](docs/unraid.md) plus the [`unraid/mealbot.xml`](unraid/mealbot.xml) template.
2. Set `DISCORD_TOKEN`, `DISCORD_GUILD_ID`, `DISCORD_CHANNEL_ID`, `MEALIE_URL`, `MEALIE_TOKEN` and `TZ`.

Images are built by GitHub Actions and pushed to `ghcr.io/bobsledboy/mealbot`:
- `:latest` follows `main`.
- `:X.Y.Z` is built for each `vX.Y.Z` tag.

### Configuration

| Variable | Required | Default | |
|---|---|---|---|
| `DISCORD_TOKEN` | yes | | Bot token |
| `DISCORD_GUILD_ID` | yes | | Your server's ID (commands are registered there, so they appear instantly) |
| `DISCORD_CHANNEL_ID` | | `0` | The only channel the bot answers in (`0` = any) |
| `MEALIE_URL` | yes | | How the bot reaches Mealie, e.g. `http://mealie:9000` |
| `MEALIE_TOKEN` | yes | | A Mealie API token |
| `MEALIE_PUBLIC_URL` | | `MEALIE_URL` | Mealie's address in your browser, for links |
| `DEFAULT_SERVINGS` | | `4` | Servings per dinner until changed with `/plan defaults` |
| `LOG_LEVEL` | | `INFO` | Log verbosity |
| `RECENT_DAYS` | | `14` | How long a made or planned recipe counts as "recent" |
| `TZ` | | `Etc/UTC` | Your time zone, so "this week" is right |
| `PUID` / `PGID` | | `99` / `100` | User the bot runs as |

## Development

```bash
uv sync
uv run ruff check .
uv run pytest
```

The integration test (`tests/test_integration.py`) runs against a real, throwaway Mealie when `MEALIE_TEST_URL` and `MEALIE_TEST_TOKEN` are set. CI starts the pinned Mealie version as a service and runs it on every push.

To run the bot locally:
1. Copy `.env.example` to `.env` and fill it in.
2. Add `MEALIE_URL` and `DATA_DIR=./data`.
3. Run `uv run mealbot`.

Design notes and decisions are in [docs/PLAN.md](docs/PLAN.md).
