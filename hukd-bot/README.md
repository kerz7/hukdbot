# HotUKDeals keyword bot

Checks HotUKDeals and posts deals matching your keywords to a Discord channel, with SAS, Amazon, eBay Sold and Google buttons.

## Setup (about 10 minutes)

**1. Get a Discord webhook.** In Discord: channel settings (cog) > Integrations > Webhooks > New Webhook > Copy Webhook URL. Treat it like a password: anyone who has it can post in your channel.

**2. Create the GitHub repository.** On github.com: + > New repository. Name it, choose **Public** (Actions is free without limits on public repositories), and create it. Click "uploading an existing file", drag in everything from inside this folder, **including the `.github` folder**, and commit.

**3. Add the webhook as a secret.** In the repository: Settings > Secrets and variables > Actions > New repository secret.
- Name: `DISCORD_WEBHOOK_URL`
- Secret: the URL from step 1

Never put the webhook in a file: the repository is public.

**4. Test it.** Actions tab > Deal bot > Run workflow > tick "Send a test message" > Run workflow. The newest deal should appear in Discord. After that it runs by itself.

## Keywords

Open `keywords.txt` on GitHub, click the pencil, edit, commit. The next check uses it.

| Line | Matches |
|---|---|
| `tower fan` | both words, in any order |
| `"air fryer"` | that exact phrase |
| `lego -duplo` | lego, but not duplo |
| `dyson max:150` | dyson at £150 or less |
| `max:5` | anything at £5 or less |

`keywords.txt` is public. To keep some private, add a secret named `KEYWORDS` in the same format, one per line.

## Good to know

- It is set to check every 5 minutes, but GitHub often starts scheduled runs late and sometimes skips them.
- The new-deals feed only holds the latest 30 deals. After a long delay the bot can miss some, though it also reads the trending feed to catch the popular ones.
- GitHub's terms say Actions is for work related to the repository's software project. A small personal bot is a grey area, and GitHub can restrict it.
- If a check fails, details are in the Actions tab.

## Running on your own PC or server instead

This checks every 2 minutes for as long as it is running. Needs Python 3.9 or newer. In PowerShell:

    $env:DISCORD_WEBHOOK_URL = "your webhook URL"
    python bot.py --loop

`python bot.py --dry-run` prints current matches without posting. Don't run this and GitHub together, or you'll get deals twice.
