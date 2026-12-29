"""
Hit periodically by a Vercel Cron Job to delete auto-delete messages whose
timer has expired. Vercel serverless functions can't sleep/schedule by
themselves, so this polling endpoint stands in for that.
"""
import sys
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import telegram_api as tg  # noqa: E402
from bot.db import deliveries_col  # noqa: E402
from bot.utils import now  # noqa: E402
from bot.config import CLEANUP_SECRET  # noqa: E402


def run_cleanup():
    due = deliveries_col().find({"deleted": False, "delete_at": {"$lte": now()}})
    count = 0
    for d in due:
        for mid in d["message_ids"]:
            tg.delete_message(d["chat_id"], mid)
        deliveries_col().update_one({"_id": d["_id"]}, {"$set": {"deleted": True}})
        count += 1
    return count


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        qs = parse_qs(urlparse(self.path).query)
        secret = (qs.get("secret") or [""])[0]
        if CLEANUP_SECRET and secret != CLEANUP_SECRET:
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"forbidden")
            return
        count = run_cleanup()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(f"cleaned {count}".encode())
