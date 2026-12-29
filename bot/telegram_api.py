"""
Minimal wrapper around the Telegram Bot HTTP API using `requests`.
No MTProto/Pyrogram here on purpose: serverless functions are short-lived,
and the plain Bot API (sendMessage/copyMessage/forwardMessage/getChatMember)
is all this bot needs.
"""
import requests
from .config import API_BASE

TIMEOUT = 15


def _call(method, payload=None, files=None):
    try:
        r = requests.post(f"{API_BASE}/{method}", data=payload, files=files, timeout=TIMEOUT)
        return r.json()
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_message(chat_id, text, reply_markup=None, parse_mode="HTML", disable_preview=True):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": disable_preview,
    }
    if reply_markup:
        import json
        payload["reply_markup"] = json.dumps(reply_markup)
    return _call("sendMessage", payload)


def edit_message_text(chat_id, message_id, text, reply_markup=None, parse_mode="HTML"):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": parse_mode,
    }
    if reply_markup:
        import json
        payload["reply_markup"] = json.dumps(reply_markup)
    return _call("editMessageText", payload)


def answer_callback_query(callback_query_id, text=None, show_alert=False):
    payload = {"callback_query_id": callback_query_id, "show_alert": show_alert}
    if text:
        payload["text"] = text
    return _call("answerCallbackQuery", payload)


def copy_message(chat_id, from_chat_id, message_id, caption=None):
    payload = {"chat_id": chat_id, "from_chat_id": from_chat_id, "message_id": message_id}
    if caption is not None:
        payload["caption"] = caption
        payload["parse_mode"] = "HTML"
    return _call("copyMessage", payload)


def forward_message(chat_id, from_chat_id, message_id):
    payload = {"chat_id": chat_id, "from_chat_id": from_chat_id, "message_id": message_id}
    return _call("forwardMessage", payload)


def delete_message(chat_id, message_id):
    return _call("deleteMessage", {"chat_id": chat_id, "message_id": message_id})


def get_chat_member(chat_id, user_id):
    return _call("getChatMember", {"chat_id": chat_id, "user_id": user_id})


def get_chat(chat_id):
    return _call("getChat", {"chat_id": chat_id})


def set_webhook(url):
    return _call("setWebhook", {"url": url})
