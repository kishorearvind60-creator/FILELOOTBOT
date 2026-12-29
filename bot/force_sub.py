from .config import FORCE_SUB_CHANNELS
from . import telegram_api as tg
from .db import settings_col


def is_force_sub_enabled():
    doc = settings_col().find_one({"_id": "global"}) or {}
    return doc.get("force_sub_enabled", True)  # on by default


def set_force_sub_enabled(value: bool):
    settings_col().update_one(
        {"_id": "global"}, {"$set": {"force_sub_enabled": value}}, upsert=True
    )


def not_joined_channels(user_id):
    """Returns the list of configured channels the user hasn't joined yet."""
    if not is_force_sub_enabled():
        return []
    missing = []
    for ch in FORCE_SUB_CHANNELS:
        resp = tg.get_chat_member(ch["id"], user_id)
        status = (resp.get("result") or {}).get("status") if resp.get("ok") else None
        if status not in ("member", "administrator", "creator"):
            missing.append(ch)
    return missing


def force_sub_keyboard(missing_channels, retry_code=""):
    buttons = [[{"text": f"Join {c['title']}", "url": c["link"]}] for c in missing_channels]
    retry_data = f"checksub:{retry_code}" if retry_code else "checksub:"
    buttons.append([{"text": "Try Again", "callback_data": retry_data}])
    return {"inline_keyboard": buttons}
