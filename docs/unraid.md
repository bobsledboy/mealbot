# Setting up mealbot on Unraid

You'll need about 15 minutes. You'll end up with two containers: **Mealie** (recipes, plans and lists, with a web UI) and **mealbot** (the Discord side).

## 1. Make the image pullable

The repository is private, so its GHCR image is private too. Pick one option:

- **Make the image public (simplest).** On GitHub, go to your profile → **Packages** → **mealbot** → **Package settings** → **Change visibility** → Public. The code stays private; only the built image is public, and it contains no secrets.
- **Or log Unraid in to GHCR.** Create a GitHub token with only `read:packages`, then run this once in the Unraid terminal:
  ```bash
  docker login ghcr.io -u bobsledboy
  ```

The package appears after the first successful CI run on `main`, under the repo's **Actions** tab.

## 2. Mealie

**Option A: Community Apps.** Install **Mealie** and set:
- Port `9925` → container `9000`
- `BASE_URL` = `http://<your-server-ip>:9925`
- `ALLOW_SIGNUP` = `false`
- `PUID` = `99`, `PGID` = `100`
- The repository tag pinned to `v3.33.0`. mealbot is tested against this version; update deliberately.

**Option B: Compose.** Use [`compose.yaml`](../compose.yaml) in step 4, which runs both containers.

Then:
1. Open Mealie and log in with `changeme@example.com` / `MyPassword`. Change the email and password straight away.
2. Optionally create a separate **mealbot** user in your household. The bot's ratings and "made it" marks belong to whichever user owns the token.
3. Go to **profile → API Tokens**, create a token named `mealbot`, and copy it.

## 3. Discord bot

1. Go to <https://discord.com/developers/applications>, click **New Application** and name it `mealbot`.
2. Under **Bot**, click **Reset Token** and copy the token. No privileged intents are needed.
3. Under **OAuth2 → URL Generator**:
   - scopes: `bot`, `applications.commands`
   - permissions: View Channels, Send Messages, Embed Links, Attach Files, Read Message History
4. Open the generated URL and add the bot to your server.
5. In Discord, turn on **Settings → Advanced → Developer Mode**. Then right-click your server → **Copy Server ID**, and right-click the meal channel → **Copy Channel ID**.

## 4. mealbot

**Option A: template.**
1. Copy [`unraid/mealbot.xml`](../unraid/mealbot.xml) to `/boot/config/plugins/dockerMan/templates-user/my-mealbot.xml`.
2. Go to **Docker → Add Container** and pick **mealbot** from the template list.
3. Fill in the tokens and IDs. Set **Mealie URL** to `http://<your-server-ip>:9925`.

**Option B: Compose Manager plugin.**
1. Click **Add New Stack**.
2. Paste in `compose.yaml`.
3. Create the stack's `.env` from [`.env.example`](../.env.example).
4. Click **Compose Up**.

Set `TZ` to your time zone (e.g. `America/New_York`). Otherwise "this week" is calculated in UTC.

## 5. Check it works

In your meal channel:
1. Run `/status`. It should say it's connected to Mealie.
2. Run `/help paste` and save the prompt it gives you, for turning cookbook photos into recipes with your chatbot.
3. Import a few recipes, add staples (`/staples add salt`, `olive oil`, …), then run `/plan week`.

## If something goes wrong

Run `/diag` in the meal channel. mealbot DMs you a report with its version, whether it can reach Mealie (and which version), a check of its settings with secrets hidden, and the most recent errors. Copy it into a chat to get help. Allow direct messages from server members, or Discord won't let the bot send it. The bot has no remote or shell access, and tokens are redacted from the report.

## Updating

- **mealbot:** Unraid's **Check for Updates** picks up new `:latest` images. To pin a release, use a tag such as `:0.1.0` instead.
- **Mealie:** read its release notes first. Check that mealbot's CI passes against the new version (bump the version in `.github/workflows/ci.yml`) before changing the tag on Unraid.

## Backups

- Mealie keeps everything in `/mnt/user/appdata/mealie`. Its **Admin → Backups** page makes a full backup zip you can restore.
- mealbot's only state is `/mnt/user/appdata/mealbot/mealbot.db`, which holds your default days and servings.
- The **Appdata Backup** plugin covers both folders.
