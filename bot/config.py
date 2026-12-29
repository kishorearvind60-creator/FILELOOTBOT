import os

# ---- Core bot config ----
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
BOT_USERNAME = os.environ.get("BOT_USERNAME", "")  # without @
API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

# ---- Database ----
MONGO_URI = os.environ.get("MONGO_URI", "")

# ---- Storage / log channels (bot must be admin in both) ----
DB_CHANNEL_ID = int(os.environ.get("DB_CHANNEL_ID", "0"))
LOG_CHANNEL_ID = int(os.environ.get("LOG_CHANNEL_ID", "0"))  # 0 = disabled

# ---- Admins (comma separated telegram user ids) ----
ADMINS = [int(x) for x in os.environ.get("ADMINS", "").split(",") if x.strip()]

# ---- Force subscribe channels ----
# Format in env: "id1:link1:title1,id2:link2:title2"
# id = channel id (e.g. -1001234567890) or @username for public channels
# link = invite link (for private) or https://t.me/username (for public)
# title = display name shown on the join button
def _parse_force_sub():
    raw = os.environ.get("FORCE_SUB_CHANNELS", "")
    channels = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        bits = part.split(":", 2)
        if len(bits) == 3:
            cid, link, title = bits
        elif len(bits) == 2:
            cid, link = bits
            title = "Join Channel"
        else:
            continue
        channels.append({"id": cid, "link": link, "title": title})
    return channels

FORCE_SUB_CHANNELS = _parse_force_sub()

# ---- Misc ----
START_MESSAGE = os.environ.get(
    "START_MESSAGE",
    "Hi {first_name}!\nI'm a file-store bot. Admins can send me files to store; "
    "anyone with a share link can fetch them here.",
)
CLEANUP_SECRET = os.environ.get("CLEANUP_SECRET", "")  # protects /api/cleanup endpoint
