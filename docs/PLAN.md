# Mealbot — Plan

A Discord bot that is a strict-command front-end for a self-hosted **Mealie** instance on Unraid.
Mealie stores everything: recipes, notes, ratings, meal plans, shopping lists and staples.
The bot adds Discord interaction, weekly-plan logic and a few settings.
The app uses no AI.

## 1. Architecture

```
Discord channel  <──>  mealbot container (Python 3.12, discord.py 2.x)
                          ├─ cogs/, ui/    slash commands + buttons/selects/modals
                          ├─ mealie/       async client (httpx)
                          ├─ planner/      weekly plan generation and tag rules (pure, testable)
                          ├─ importer/     paste template, ingredient parsing, metric conversion
                          ├─ aisles.py     keyword guess of supermarket aisles
                          └─ mealbot.db    SQLite: per-user defaults + plan rules
                                   │  REST + API token
                                   ▼
                       Mealie container (pinned v3.x, SQLite, built-in backups)
                       └─ web UI for browsing recipes and photos
```

- **Source of truth:** Mealie. The bot's SQLite only holds things Mealie has no place for:
  - per-user defaults (days, servings)
  - per-user plan rules
  - Unconfirmed draft plans and the newest list message per list are kept in memory only (see §10).
- **Auth:** at first, a single Mealie API token for a "mealbot" user in your household.
  - Allowing more users later: a `/link` command stores each Discord user's own Mealie token.
  - Ratings and "made it" then go to that user's Mealie account.
  - Defaults are already stored per Discord user from day one.
- **Mealie version:** pinned in the Compose file. The bot checks `/api/app/about` at startup and in `/status`, and warns on a version it hasn't been tested with.

## 2. Mealie API used (confirmed in Mealie v3 source)

| Need | Endpoint |
|---|---|
| Import from URL | `POST /api/recipes/create/url` |
| Import pasted recipe (as schema.org JSON) | `POST /api/recipes/create/html-or-json` |
| Search / list recipes | `GET /api/recipes?search=…` |
| Recipe detail, rate, notes, tags | `GET/PATCH /api/recipes/{slug}` (ratings via user ratings endpoint) |
| Mark "made it" | `PATCH /api/recipes/{slug}/last-made` |
| Parse ingredient lines | `POST /api/parser/ingredients` (non-AI parser) |
| Meal plan entries | `GET/POST/PUT/DELETE /api/households/mealplans` |
| Shopping lists / items | `/api/households/shopping/lists`, `/api/households/shopping/items` |
| Add a recipe's ingredients to a list (scaled) | `POST /api/households/shopping/lists/{id}/recipe` |
| Staples ("on hand", per household) | food's `householdsWithIngredientFood`. When a recipe is added to a list, Mealie automatically skips foods marked on hand. |

## 3. Commands

**Recipes**
- `/recipe import url:` — scrapes the page and replies with a card: title, image, time, servings, link to Mealie.
  - If a site fails, the bot says so and suggests the paste route.
- `/recipe paste` — opens a modal with a text box. A `file:` attachment option handles recipes over Discord's 4000-character limit.
  - Accepts the bot's text template (below) or schema.org Recipe JSON.
- `/recipe search query:` — lists matches with ratings and when each was last made.
- `/recipe show name:` — the full recipe card (autocomplete on name).
- `/recipe rate name: stars:`
- `/recipe note name: text:`
- `/recipe made name:`
- `/recipe tag name: tags:`
- `/recipe metric [name:]` — converts one recipe, or all saved recipes, to metric (see §10).
- `/recipe delete name:` — asks for confirmation.

**Paste template.** You'd ask your photo-reading chatbot to output exactly this:
```
Title: Chicken Tikka Masala
Servings: 4
Prep: 20 min
Cook: 40 min
Tags: indian, chicken
Ingredients:
- 1.5 lb chicken thighs
- 1 cup plain yogurt
Instructions:
1. Marinate the chicken...
2. ...
Notes: Better the next day.
Source: Cookbook name, p. 112
```
The bot parses this, sends the ingredient lines through Mealie's parser, and creates the recipe.
The bot's `/help paste` command outputs a ready-made prompt you can give your chatbot.

**Meal plan**
- `/plan week [start:]` — start defaults to next Sunday. Steps are in §4.
- `/plan show [week:]`
- `/plan set day: [recipe:] [servings:]` — sets a specific recipe and/or servings on a day (autocomplete on recipe).
- `/plan clear [week:]`
- `/plan defaults` — shows and edits default days and servings (4).
- `/plan rules` · `/plan rule-add tag: kind: [count:] [days:]` · `/plan rule-remove` — per-user rules by Mealie tag (see §4a).

**Shopping list**
- `/list make [week:]` — builds the list from the confirmed plan (details in §5).
- `/list show`
- `/list add items:` — your own items (milk, bin bags), comma-separated. The list message also has an **➕ Add item** button.
- `/list add-recipe name:`
- `/list remove-recipe name:`
- `/list clear-checked`

**Aisles**
- `/aisle set food: aisle:` · `/aisle fill` — see §5.

**Staples**
- `/staples add food:`
- `/staples remove food:`
- `/staples list`

Staples are foods marked "on hand" in Mealie and are skipped on every list.

**Other**
- `/help`
- `/status` — checks the Mealie connection and version.
- `/diag` — DMs the invoker a redacted report: bot and Mealie versions, connectivity, config sanity, recent errors. No remote access is given to the bot.

## 4. Weekly plan flow

1. **Choose days.** `/plan week` posts a day picker. It always opens with no days selected; "Use default days" (shown only if you've saved defaults) fills them in:
   ```
   Plan for week of Sun Dec 27
   [Sun] [Mon] [Tue] [Wed] [Thu] [Fri] [Sat]     ← toggles; nothing is selected when it opens
   [Generate]  [Use default days]  [Save days as default]  [Cancel]
   ```
2. **Generate a draft.** The bot picks one dinner per selected day, using only saved recipes:
   - no repeats within the week
   - recipes cooked or planned in the last 14 days come last
   - higher ratings are slightly preferred

   Optional tag rules (§4a) are applied on top of these.
   The draft looks like this:
   ```
   Sun  Sheet-pan Gnocchi        serves 4
   Tue  Chicken Tikka Masala     serves 4
   Thu  Black Bean Tacos         serves 4
   [🔁 Sun] [🔁 Tue] [🔁 Thu]               ← swap that day for another random pick
   [✅ Confirm] [🎲 Regenerate all] [✖ Cancel]
   ```
   - Each dinner just shows how many it serves. No leftovers prompt and no lunch entries.
   - Every dinner is scaled to your default servings (4). `/plan set` can override a day's servings.
   - To put a particular recipe on a day, use `/plan set` while the draft is open.
3. **Confirm.** The bot writes one dinner entry per day to Mealie, with the servings in the entry.

   It then offers a **[🛒 Make shopping list]** button.

### 4a. Plan rules
A rule is `{tag, min, max, days}` on recipe tags, stored per Discord user in `state.db` (`plan_rules`). `kind` maps to it: *exactly N* = min N, max N; *at least N* = min N; *at most N* = max N; *never* = max 0. `days` limits which days count (e.g. "no slow on weekdays": tag `slow`, never, weekdays). A tag matches a recipe's tag name or slug, case-insensitively.
- Rules are soft. The generator tries 60 randomised greedy attempts and keeps the one with the fewest misses; recipes still never repeat, and fresh-first and rating weighting still apply among the choices that fit. When a rule can't be met (too few tagged recipes, or conflicting rules) the plan is still produced and the draft embed lists "Rules not met" with the reason.
- 🔁 swap and `/plan set` re-check the rules; the embed's Rules field is recomputed on every refresh. With no rules, picking is exactly as before.
- Rules that apply to none of the planned days are skipped.

## 5. Shopping list

- **Building the list:**
  - The bot creates or reuses a Mealie list named "Week of Dec 27".
  - It adds each planned recipe scaled to its servings: scale = target servings ÷ recipe yield. If a recipe's yield is unknown, it uses 1× and flags it.
  - Mealie combines matching food + unit lines and skips staples.
- **Aisles:** the list is grouped by supermarket aisle, in store-walk order: Fruit & Veg, Bakery, Meat & Seafood, Deli, Dairy & Eggs, Pantry, Herbs & Spices, Frozen, Drinks, Household. Anything unmatched goes under "Other".
  - Each aisle is a Mealie label. When a list is shown, any item without a label gets one from a keyword guess on its name (`src/mealbot/aisles.py`, no AI). The longest matching phrase wins, so "coconut milk" is Pantry and "chicken stock" is Pantry, not Dairy or Meat.
  - The guess is saved on the Mealie food, so later lists (and the Mealie app) have it too. A label you set yourself in Mealie is never overwritten.
  - `/aisle set food: aisle:` fixes a wrong guess for good and moves that food's items on the current list. It also works for a free-text item such as "bin bags" (a food is created for it). `/aisle fill` guesses an aisle for every food that has none.
- **Discord message:** grouped by aisle (Mealie label), then alphabetical; labels outside the aisle list come after, A–Z.
  - Discord allows only 5 rows per message. So the list is shown in pages of up to 25 items, each page as a multi-select whose selected options are the checked items.
  - Page buttons: [◀] [▶] [🔄 Refresh] [Clear checked].
- **Two-way sync:** ticking an item in Discord updates Mealie.
  - Refresh pulls changes made in the Mealie web or mobile UI.
  - The message also auto-refreshes whenever anyone interacts with it.

## 6. Repo, CI and deployment

```
mealbot/
  src/mealbot/{bot.py, config.py, state.py, aisles.py, shopping.py, diagnostics.py,
               cogs/, ui/, mealie/, planner/, importer/}
  tests/            pytest; unit tests plus an integration test against a real Mealie
  docs/PLAN.md, docs/unraid.md
  Dockerfile        multi-stage, python:3.12-slim, non-root
  compose.yaml      mealie + mealbot, appdata volumes
  unraid/mealbot.xml   Unraid template
  .github/workflows/ci.yml       ruff + tests (incl. integration vs pinned Mealie) on every push/PR;
                                 on push, publishes ghcr.io/bobsledboy/mealbot:{latest, sha, X.Y.Z}
```

- **Tooling:** dependencies are managed with `uv`. Images are built for amd64 only.
- **Configuration** (environment variables):
  - `DISCORD_TOKEN`
  - `DISCORD_GUILD_ID`
  - `DISCORD_CHANNEL_ID` — the bot only responds there (0 = any channel)
  - `MEALIE_URL` — e.g. `http://mealie:9000` on the same Docker network
  - `MEALIE_TOKEN`
  - `TZ`
  - Optional: `MEALIE_PUBLIC_URL`, `DEFAULT_SERVINGS`, `RECENT_DAYS`, `LOG_LEVEL` (see the README)
- **Appdata:**
  - `/mnt/user/appdata/mealie` holds recipes, images and Mealie's built-in backups.
  - `/mnt/user/appdata/mealbot` holds `mealbot.db`.
  - The Appdata Backup plugin covers both. A `/backup` command that triggers a Mealie backup can come later.
- **Install on Unraid:** either the Compose Manager plugin with `compose.yaml`, or two templates: a Mealie template pasted from the terminal (see `docs/unraid.md`) plus `mealbot.xml`.
- **Updates:** pull the new `:latest` tag, or pin a `vX.Y.Z` tag.

## 7. Build phases (each ends deployable)

0. **Spike:** run pinned Mealie, generate an API token, and exercise every endpoint in §2 with a small script. Lock in request and response shapes.
1. **Skeleton:** repo, config, Mealie client, `/status`, Dockerfile, CI, GHCR release, Compose file and Unraid template. *You deploy it and confirm it connects.*
2. **Recipes:** import url, paste (template + JSON), search, show, rate, note, made, tag, delete.
3. **Staples.**
4. **Weekly plan:** day picker, generator, swaps, servings, confirm to Mealie, `/plan set|show|clear|defaults`.
5. **Shopping list:** build from plan, paginated check-off message, sync, add/remove recipe.
6. **Polish:** `/help`, error messages, docs/unraid.md walkthrough, backup notes.

## 8. Not doing for now
- nutrition
- scheduled reminders
- AI features
- multi-household
- separate Mealie logins per Discord user (everyone shares the one token; `/link` is the idea if needed)

## 9. Decisions
- **Servings:** each planned dinner shows "serves N". Default 4, editable per day. No leftovers prompt.
- **Recipe selection:** random, no repeats within the week, recent recipes last, slight preference for higher ratings.
- **Shopping list:** built from the plan, with add/remove-recipe commands for adjustments.
- **Repo name:** `mealbot`.

## 10. Status and implementation notes (updated 2026-12-22)

Phases 0–6 are built, plus own list items, aisle grouping, plan rules, metric conversion and `/diag`. Testing so far:
- Unit tests pass.
- An end-to-end integration test passes against a real Mealie 3.33.0. It covers import, parsing, planning, list merging and staples, check-off, recipe removal, ratings and recency.
- The Docker image builds and runs as 99:100.
- The bot is installed on the Unraid server and is being smoke tested in Discord. No release tag has been cut yet.

What building it showed, beyond §2:
- **Mealie imports ingredients as plain text.** The bot runs Mealie's NLP parser (`POST /parser/ingredients`, no AI) after every import. It matches results to existing foods and units, creates missing ones, and saves the structured ingredients. Lines the parser is less than 85% sure of stay as plain text, so "salt and pepper to taste" isn't cut down to just "salt".
- **Recipes are stored in metric.** On import the bot says what measures it thinks the recipe uses (US, metric cups or UK, guessed from the site's domain) and offers buttons to convert with US, metric-cup or UK measures, or leave it. Recipes with no non-metric units are left alone. Each ingredient with a US/imperial unit is converted. A metric amount already in the source line ("1 cup (240 ml) milk") is used as is. Otherwise the bot converts with US measures (cup 240 ml, tbsp 15 ml, oz 28 g, lb 454 g), rounded to kitchen amounts. Sites ending `.au` keep cups and tablespoons, since those are already metric there (250 ml, 20 ml). Teaspoons stay. Oven temperatures in the method change from °F to °C. Mealie's scraper doesn't expose a site's metric toggle, so the bot can't scrape a separate metric version. `/recipe metric` converts one recipe, or all saved recipes if no name is given.
- **"Last made" is per household.** It lives at `/households/self/recipes/{slug}`, not on the recipe. The planner finds recent recipes with `queryFilter=lastMade >= "<date>"`, plus meal-plan entries from the last 14 days.
- **Servings are stored on the plan entry** as `recipeScale`. The shopping list uses the same scale, so plan, list and Mealie's UI all agree.
- **Default week.** Commands that take a week (`/plan show|set|clear`, `/list …`) default to next week if it already has dinners, otherwise this week. `/plan week` defaults to the coming Sunday.
- **Draft plans live in memory for 30 minutes.** A restart drops an unconfirmed draft. Confirmed plans, and the shopping-list and "Make shopping list" buttons, keep working after a restart because their state is in their IDs.
- **Re-planning a week** replaces dinners only on the days you pick. If the list already exists, `/list make` returns it unchanged; `rebuild:True` remakes it from the current plan.
- **Running Mealie from source needs NLTK data for the parser.** The official Docker image already includes it.

- **Sharing a list.** Everyone in the channel uses the same Mealie list. Ticking only changes items you actually toggled, so an out-of-date message can't undo someone else's ticks. When anyone changes the list, the bot also refreshes the newest list message it posted (remembered in memory until a restart); older messages update when you press 🔄 Refresh or use them.
