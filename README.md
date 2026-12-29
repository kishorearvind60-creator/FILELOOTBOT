# File Store Bot (Vercel + MongoDB)

A personal Telegram file-store bot: admins store files, everyone else fetches
them with a share link. Runs as a Vercel serverless webhook — no server to
keep alive.

## Features
- Admin-only upload via `/genlink` (fixed link) or `/special_link` (editable later)
- `/batch` — copy a range of messages straight from a channel
- `/addto` / `/removefrom` — edit an existing `/special_link`
- Force-subscribe (public or private channels), toggle in `/settings`
- Optional per-link: caption, password, auto-delete timer, expiry date
- `/search` by caption
- `/broadcast`, `/ban`, `/unban`, `/stats`
- Activity log channel (optional)

## 1. Create the bot
1. Talk to **@BotFather** → `/newbot` → grab the token → `BOT_TOKEN`
2. Note the bot's username (without `@`) → `BOT_USERNAME`

## 2. Create two channels
1. **Storage channel** (private): make the bot an **admin** in it. This is
   where every stored file actually lives. Get its id by posting anything
   there and forwarding that post to `@userinfobot` → `DB_CHANNEL_ID`
   (looks like `-100xxxxxxxxxx`).
2. **Log channel** (optional, private): same idea → `LOG_CHANNEL_ID`. Leave
   as `0` to disable logging.

## 3. Force-subscribe channel(s) (optional)
For each channel you want to require users to join, make the bot an admin
there too (needed so it can check membership), then note:
- its id (same trick as above)
- an invite link (public channel: `https://t.me/username`; private: an
  invite link from channel settings)
- a display title for the join button

Put them in `FORCE_SUB_CHANNELS` as `id:link:title`, comma-separated for
more than one. Leave the variable empty to skip force-subscribe entirely.

## 4. Database — MongoDB Atlas (free)
1. Create a free cluster at https://www.mongodb.com/cloud/atlas
2. Create a database user + password
3. Network Access → allow `0.0.0.0/0` (Vercel's IPs aren't fixed)
4. Copy the connection string → `MONGO_URI`

## 5. Deploy to Vercel
1. Push this folder to a GitHub repo (code only — **not** your database;
   MongoDB Atlas is the database, GitHub just hosts the source code)
2. Import the repo on https://vercel.com/new
3. In Project → Settings → Environment Variables, add every variable from
   `.env.example` with your real values
4. Deploy

## 6. Point Telegram at your deployment
Once deployed you'll have a URL like `https://your-project.vercel.app`.
Set the webhook (replace both placeholders) by opening this URL once in a
browser or with `curl`:

```
https://api.telegram.org/bot<BOT_TOKEN>/setWebhook?url=https://your-project.vercel.app/webhook
```

You should see `{"ok":true,"result":true,...}`.

## 7. Auto-delete cron
`vercel.json` already defines a cron hitting `/cleanup` every 5 minutes to
delete messages whose auto-delete timer expired.
**Note:** Vercel's free (Hobby) plan currently limits cron jobs to once a
day; sub-hourly schedules need a paid plan. On Hobby, either upgrade, or
call `https://your-project.vercel.app/cleanup?secret=<CLEANUP_SECRET>`
yourself from any free external cron service (e.g. cron-job.org) every few
minutes.

## 8. Try it
- DM the bot `/start` — should reply with the welcome message
- As an admin, `/genlink`, send a file, `/done`, skip through the prompts —
  you'll get back a `t.me/<bot>?start=<code>` link
- Open that link as any user — force-subscribe check runs first, then the
  file arrives

## Notes
- This is a single bot for your own use — there's no "clone network" /
  multi-bot management here on purpose.
- Soft-delete only: `/delete <code>` deactivates a link but doesn't erase
  the underlying message from the storage channel.
# FILELOOTBOT
