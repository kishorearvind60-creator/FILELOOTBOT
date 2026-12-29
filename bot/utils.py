import secrets
import time
import hashlib


def gen_code(n=8):
    """URL-safe random code used in the /start deep link."""
    return secrets.token_urlsafe(n).replace("-", "a").replace("_", "b")


def now():
    return int(time.time())


def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


def deep_link(bot_username: str, code: str) -> str:
    return f"https://t.me/{bot_username}?start={code}"


def human_time(seconds: int) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h"
    days = hours // 24
    return f"{days}d"


def parse_duration(text: str):
    """
    Parse strings like '30m', '2h', '1d' into seconds.
    Returns None if it doesn't look like a duration.
    """
    text = text.strip().lower()
    if not text or not text[-1] in "smhd":
        return None
    try:
        value = int(text[:-1])
    except ValueError:
        return None
    unit = text[-1]
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    return value * mult
