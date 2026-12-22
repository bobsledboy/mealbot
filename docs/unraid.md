# Setting up mealbot on Unraid

You'll need about 15 minutes. You'll end up with two containers: **Mealie** (recipes, plans and lists, with a web UI) and **mealbot** (the Discord side). The mealbot image at `ghcr.io/bobsledboy/mealbot` is public, so no registry login is needed.

## 1. Mealie

Community Apps has no entry that uses the official Mealie image, so add a template from the Unraid terminal. Change the IP on the first line to your server's:

```bash
IP=192.168.1.10
cat > /boot/config/plugins/dockerMan/templates-user/my-mealie.xml <<EOF
<?xml version="1.0"?>
<Container version="2">
  <Name>mealie</Name>
  <Repository>ghcr.io/mealie-recipes/mealie:v3.33.0</Repository>
  <Network>bridge</Network>
  <Shell>bash</Shell>
  <Privileged>false</Privileged>
  <WebUI>http://[IP]:[PORT:9000]/</WebUI>
  <Config Name="Web UI" Target="9000" Default="9925" Mode="tcp" Type="Port" Display="always" Required="true" Mask="false">9925</Config>
  <Config Name="Data" Target="/app/data" Default="/mnt/user/appdata/mealie" Mode="rw" Type="Path" Display="always" Required="true" Mask="false">/mnt/user/appdata/mealie</Config>
  <Config Name="Base URL" Target="BASE_URL" Type="Variable" Display="always" Required="true" Mask="false">http://$IP:9925</Config>
  <Config Name="PUID" Target="PUID" Type="Variable" Display="always" Required="true" Mask="false">99</Config>
  <Config Name="PGID" Target="PGID" Type="Variable" Display="always" Required="true" Mask="false">100</Config>
  <Config Name="Time zone" Target="TZ" Type="Variable" Display="always" Required="true" Mask="false">Australia/Perth</Config>
  <Config Name="Allow signup" Target="ALLOW_SIGNUP" Type="Variable" Display="always" Required="true" Mask="false">false</Config>
</Container>
EOF
```

Then go to **Docker → Add Container**, pick **mealie** under **Template**, check **Base URL**, and click **Apply**. Change the time zone if you're not in Perth.

The tag is pinned to `v3.33.0`. mealbot is tested against this version; update deliberately.

Prefer Compose? Use [`compose.yaml`](../compose.yaml) in step 3, which runs both containers.

Once Mealie is up:
1. Open Mealie and log in with `changeme@example.com` / `MyPassword`. Change the email and password straight away.
2. Optionally create a separate **mealbot** user in your household. The bot's ratings and "made it" marks belong to whichever user owns the token.
3. Go to **profile → API Tokens**, create a token named `mealbot`, and copy it.

## 2. Discord bot

1. Go to <https://discord.com/developers/applications>, click **New Application** and name it `mealbot`.
2. Under **Bot**, click **Reset Token** and copy the token. No privileged intents are needed.
3. Under **OAuth2 → URL Generator**:
   - scopes: `bot`, `applications.commands`
   - permissions: View Channels, Send Messages, Embed Links, Attach Files, Read Message History
4. Open the generated URL and add the bot to your server.
5. In Discord, turn on **Settings → Advanced → Developer Mode**. Then right-click your server → **Copy Server ID**, and right-click the meal channel → **Copy Channel ID**.

## 3. mealbot

**Option A: template.**
1. In the Unraid terminal, download the template:
   ```bash
   wget -O /boot/config/plugins/dockerMan/templates-user/my-mealbot.xml https://raw.githubusercontent.com/bobsledboy/mealbot/main/unraid/mealbot.xml
   ```
2. Go to **Docker → Add Container** and pick **mealbot** from the template list.
3. Fill in the tokens and IDs. Set **Mealie URL** to `http://<your-server-ip>:9925`.

**Option B: Compose Manager plugin.**
1. Click **Add New Stack**.
2. Paste in `compose.yaml`.
3. Create the stack's `.env` from [`.env.example`](../.env.example).
4. Click **Compose Up**.

Set `TZ` to your time zone (e.g. `Australia/Perth`). Otherwise "this week" is calculated in UTC.

## 4. Check it works

In your meal channel:
1. Run `/status`. It should say it's connected to Mealie.
2. Run `/help paste` and save the prompt it gives you, for turning cookbook photos into recipes with your chatbot.
3. Import a few recipes, add staples (`/staples add salt`, `olive oil`, …), then run `/plan week`.

## If something goes wrong

Run `/diag` in the meal channel. mealbot DMs you a report with its version, whether it can reach Mealie (and which version), a check of its settings with secrets hidden, and the most recent errors. Copy it into a chat to get help. Allow direct messages from server members, or Discord won't let the bot send it. The bot has no remote or shell access, and tokens are redacted from the report.

## Updating

- **mealbot:** Unraid's **Check for Updates** picks up new `:latest` images. To pin a release, use a tag such as `:0.1.0` instead.

### Automatic mealbot updates

Every push to `main` publishes a new `:latest` image. To have Unraid pick it up on its own, use the **Auto Update Applications** plugin and update mealbot only. Mealie stays pinned and is updated by hand.
1. **Apps** tab → search **Auto Update Applications** → **Install**.
2. **Settings → Auto Update Applications**. Set **Update applications** to **Yes**.
3. Set **Update Docker containers** to **Yes**, and choose **Only selected** (or the equivalent per-container list) so that only **mealbot** is ticked. Leave **mealie** off.
4. Set the schedule to **Custom** with the cron `*/30 * * * *` (every 30 minutes).
5. Click **Apply**.

Updates arrive after CI has built and published the image, so a push can take a few minutes plus up to 30 for the check. Run `/diag` to see the running mealbot version. If a bad build lands, switch the container to a pinned tag such as `:0.1.0` and turn auto update off for it.
- **Mealie:** read its release notes first. Check that mealbot's CI passes against the new version (bump the version in `.github/workflows/ci.yml`) before changing the tag on Unraid.

## Backups

What needs saving:
- Mealie: `/mnt/user/appdata/mealie` (all recipes, plans and lists).
- mealbot: `/mnt/user/appdata/mealbot`, which holds `mealbot.db` with your default days and servings.

Set up the **Appdata Backup** plugin:
1. **Apps** tab → search **Appdata Backup** → **Install**. (Not the deprecated "CA Appdata Backup / Restore".)
2. **Settings → Appdata Backup**. Set the **backup destination** to a share on a different disk from appdata, such as the array.
3. In the container list, make sure **mealie** and **mealbot** are not excluded, and leave **stop container before backup** on so Mealie's database is copied cleanly.
4. Turn on a **schedule** (for example weekly at 3 AM) and set how many backups to keep (for example 4).
5. Click **Apply**, then **Backup now** once, and check the destination has a dated folder containing both containers.

Before any Mealie update, also make a restorable zip from **Admin → Backups → Create** inside Mealie.
