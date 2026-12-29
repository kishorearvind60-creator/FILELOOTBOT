"""
Core update dispatcher + all command/callback logic.
"""
import time
from . import telegram_api as tg
from . import force_sub
from .config import (
    ADMINS, DB_CHANNEL_ID, LOG_CHANNEL_ID, BOT_USERNAME, START_MESSAGE,
)
from .db import files_col, users_col, banned_col, sessions_col, settings_col, deliveries_col
from .utils import gen_code, now, hash_password, deep_link, human_time, parse_duration


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------

def is_admin(user_id):
    return user_id in ADMINS


def log(text):
    if LOG_CHANNEL_ID:
        tg.send_message(LOG_CHANNEL_ID, text)


def is_banned(user_id):
    return banned_col().find_one({"_id": user_id}) is not None


def is_maintenance():
    doc = settings_col().find_one({"_id": "global"}) or {}
    return doc.get("maintenance", False)


def touch_user(user):
    users_col().update_one(
        {"_id": user["id"]},
        {
            "$set": {
                "first_name": user.get("first_name", ""),
                "username": user.get("username", ""),
            },
            "$setOnInsert": {"joined_at": now()},
        },
        upsert=True,
    )


def get_session(user_id):
    return sessions_col().find_one({"_id": user_id})


def set_session(user_id, state, data=None):
    sessions_col().update_one(
        {"_id": user_id},
        {"$set": {"state": state, "data": data or {}, "updated_at": now()}},
        upsert=True,
    )


def clear_session(user_id):
    sessions_col().delete_one({"_id": user_id})


HELP_TEXT = (
    "<b>Available commands</b>\n\n"
    "/start - check I'm alive\n"
    "/genlink - store one or more files, get a shareable link (admins)\n"
    "/special_link - like /genlink, but the link stays editable (admins)\n"
    "/batch - copy a range of messages from a channel into a link (admins)\n"
    "/addto &lt;code&gt; - add more files to an editable link (admins)\n"
    "/removefrom &lt;code&gt; &lt;index&gt; - remove one file from a link (admins)\n"
    "/delete &lt;code&gt; - deactivate a stored link (admins)\n"
    "/search &lt;text&gt; - find stored files by caption\n"
    "/broadcast - reply to a message to send it to all users (admins)\n"
    "/ban &lt;user_id&gt; / /unban &lt;user_id&gt; - manage users (admins)\n"
    "/stats - usage numbers (admins)\n"
    "/settings - toggle force-subscribe / maintenance mode (admins)\n"
    "/cancel - cancel whatever multi-step command is in progress\n"
)


# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------

def dispatch(update: dict):
    if "callback_query" in update:
        handle_callback(update["callback_query"])
        return
    if "message" in update:
        handle_message(update["message"])
        return


# ----------------------------------------------------------------------
# Message handling
# ----------------------------------------------------------------------

def handle_message(message: dict):
    user = message.get("from") or {}
    user_id = user.get("id")
    chat_id = message["chat"]["id"]
    text = message.get("text", "") or ""

    if not user_id:
        return

    if is_banned(user_id):
        tg.send_message(chat_id, "You are banned from using this bot.")
        return

    touch_user(user)

    if is_maintenance() and not is_admin(user_id):
        tg.send_message(chat_id, "The bot is under maintenance right now. Please check back later.")
        return

    session = get_session(user_id)

    # Commands always take priority over an in-progress session,
    # except plain text which a session may be waiting for.
    if text.startswith("/"):
        parts = text.split()
        cmd = parts[0].split("@")[0].lower()
        args = parts[1:]
        route_command(cmd, args, message, user_id, chat_id, session)
        return

    if session:
        handle_session_step(message, session, user_id, chat_id)
        return

    # No session, not a command -> if admin forwarded/sent a file directly,
    # nudge them toward /genlink instead of silently ignoring it.
    if is_admin(user_id) and any(k in message for k in ("document", "photo", "video", "audio", "voice", "animation")):
        tg.send_message(chat_id, "To store this, start with /genlink first, then send me the file(s).")


def route_command(cmd, args, message, user_id, chat_id, session):
    if cmd == "/start":
        cmd_start(args, message, user_id, chat_id)
    elif cmd == "/help":
        tg.send_message(chat_id, HELP_TEXT)
    elif cmd == "/cancel":
        clear_session(user_id)
        tg.send_message(chat_id, "Cancelled.")
    elif cmd == "/genlink" and is_admin(user_id):
        cmd_genlink(chat_id, user_id, editable=False)
    elif cmd == "/special_link" and is_admin(user_id):
        cmd_genlink(chat_id, user_id, editable=True)
    elif cmd == "/batch" and is_admin(user_id):
        cmd_batch_start(chat_id, user_id)
    elif cmd == "/done":
        cmd_done(chat_id, user_id, session)
    elif cmd == "/skip":
        cmd_skip(chat_id, user_id, session)
    elif cmd == "/addto" and is_admin(user_id):
        cmd_addto(chat_id, user_id, args)
    elif cmd == "/removefrom" and is_admin(user_id):
        cmd_removefrom(chat_id, args)
    elif cmd == "/delete" and is_admin(user_id):
        cmd_delete(chat_id, args)
    elif cmd == "/search":
        cmd_search(chat_id, args)
    elif cmd == "/broadcast" and is_admin(user_id):
        cmd_broadcast(chat_id, message)
    elif cmd == "/ban" and is_admin(user_id):
        cmd_ban(chat_id, args)
    elif cmd == "/unban" and is_admin(user_id):
        cmd_unban(chat_id, args)
    elif cmd == "/stats" and is_admin(user_id):
        cmd_stats(chat_id)
    elif cmd == "/settings" and is_admin(user_id):
        cmd_settings(chat_id)
    else:
        if is_admin(user_id):
            tg.send_message(chat_id, "Unknown command, or not allowed right now. /help for the list.")
        # silently ignore unknown commands from non-admins


# ----------------------------------------------------------------------
# /start (plain + deep-link retrieval)
# ----------------------------------------------------------------------

def cmd_start(args, message, user_id, chat_id):
    first_name = (message.get("from") or {}).get("first_name", "there")

    if not args:
        kb = {
            "inline_keyboard": [
                [{"text": "Help", "callback_data": "help"}, {"text": "About", "callback_data": "about"}],
            ]
        }
        if is_admin(user_id):
            kb["inline_keyboard"].append(
                [{"text": "Settings", "callback_data": "opensettings"}, {"text": "Stats", "callback_data": "openstats"}]
            )
        tg.send_message(chat_id, START_MESSAGE.format(first_name=first_name), reply_markup=kb)
        return

    code = args[0]
    deliver_code(chat_id, user_id, code)


def deliver_code(chat_id, user_id, code, password_attempt=None):
    doc = files_col().find_one({"_id": code, "deleted": {"$ne": True}})
    if not doc:
        tg.send_message(chat_id, "This link is invalid or was deleted.")
        return

    missing = force_sub.not_joined_channels(user_id)
    if missing:
        tg.send_message(
            chat_id,
            "You need to join the channel(s) below before I can send this file.",
            reply_markup=force_sub.force_sub_keyboard(missing, retry_code=code),
        )
        return

    if doc.get("expires_at") and now() > doc["expires_at"]:
        tg.send_message(chat_id, "This link has expired.")
        return

    if doc.get("password_hash"):
        if password_attempt is None or hash_password(password_attempt) != doc["password_hash"]:
            set_session(user_id, "awaiting_password_for", {"code": code})
            tg.send_message(chat_id, "This file is password protected. Send the password to continue.")
            return
        clear_session(user_id)

    sent_ids = []
    for i, m in enumerate(doc["messages"]):
        caption = doc.get("caption") if i == 0 else None
        resp = tg.copy_message(chat_id, DB_CHANNEL_ID, m["message_id"], caption=caption)
        result = resp.get("result")
        if result:
            sent_ids.append(result["message_id"])

    files_col().update_one({"_id": code}, {"$inc": {"downloads": 1}})

    if doc.get("auto_delete_seconds") and sent_ids:
        deliveries_col().insert_one(
            {
                "chat_id": chat_id,
                "message_ids": sent_ids,
                "delete_at": now() + doc["auto_delete_seconds"],
                "deleted": False,
            }
        )
        tg.send_message(
            chat_id, f"(This will auto-delete in {human_time(doc['auto_delete_seconds'])}.)"
        )

    log(f"\U0001F4E4 Delivered <code>{code}</code> to user {user_id}")


# ----------------------------------------------------------------------
# /genlink + /special_link collection flow
# ----------------------------------------------------------------------

def cmd_genlink(chat_id, user_id, editable):
    set_session(user_id, "collecting", {"messages": [], "editable": editable})
    tg.send_message(
        chat_id,
        "Send me the file(s)/message(s) you want to store, one by one.\n"
        "Send /done when finished, or /cancel to abort.",
    )


def cmd_batch_start(chat_id, user_id):
    set_session(user_id, "awaiting_batch_first", {})
    tg.send_message(
        chat_id,
        "Forward me the <b>first</b> message of the range from the source channel "
        "(I must already be a member/admin there).",
    )


def handle_session_step(message, session, user_id, chat_id):
    state = session["state"]
    data = session.get("data", {})
    text = message.get("text", "") or ""

    if state == "collecting":
        file_keys = ("document", "photo", "video", "audio", "voice", "animation", "text")
        if not any(k in message for k in file_keys):
            return
        # store a copy in the DB channel so retrieval doesn't depend on the
        # admin's own chat history
        if "text" in message and not any(k in message for k in file_keys[:-1]):
            resp = tg.send_message(DB_CHANNEL_ID, message["text"])
        else:
            resp = tg.copy_message(DB_CHANNEL_ID, chat_id, message["message_id"])
        result = resp.get("result")
        if not result:
            tg.send_message(chat_id, "Couldn't store that one, try again.")
            return
        data["messages"].append({"message_id": result["message_id"]})
        set_session(user_id, "collecting", data)
        tg.send_message(chat_id, f"Added. ({len(data['messages'])} so far) Send more, or /done.")
        return

    if state == "awaiting_batch_first":
        fwd = message.get("forward_from_chat")
        if not fwd:
            tg.send_message(chat_id, "That wasn't a forwarded channel message. Forward the first message again.")
            return
        data = {"source_chat": fwd["id"], "first_id": message["forward_from_message_id"]}
        set_session(user_id, "awaiting_batch_last", data)
        tg.send_message(chat_id, "Got it. Now forward the <b>last</b> message of the range.")
        return

    if state == "awaiting_batch_last":
        fwd = message.get("forward_from_chat")
        if not fwd or fwd["id"] != data["source_chat"]:
            tg.send_message(chat_id, "That must be forwarded from the same channel. Try again.")
            return
        last_id = message["forward_from_message_id"]
        first_id, source_chat = data["first_id"], data["source_chat"]
        lo, hi = min(first_id, last_id), max(first_id, last_id)
        if hi - lo > 300:
            tg.send_message(chat_id, "That range is too large (max 300 messages). Try a smaller range.")
            clear_session(user_id)
            return
        stored = []
        for mid in range(lo, hi + 1):
            resp = tg.copy_message(DB_CHANNEL_ID, source_chat, mid)
            result = resp.get("result")
            if result:
                stored.append({"message_id": result["message_id"]})
        if not stored:
            tg.send_message(chat_id, "Couldn't copy any messages from that range (check the bot is a member there).")
            clear_session(user_id)
            return
        set_session(user_id, "awaiting_caption", {"messages": stored, "editable": False})
        tg.send_message(chat_id, f"Copied {len(stored)} messages. Send a caption, or /skip.")
        return

    if state == "awaiting_caption":
        caption = None if text.strip() == "/skip" else text
        data["caption"] = caption
        set_session(user_id, "awaiting_password", data)
        tg.send_message(chat_id, "Password protect this link? Send a password, or /skip.")
        return

    if state == "awaiting_password":
        pw_hash = None if text.strip() == "/skip" else hash_password(text.strip())
        data["password_hash"] = pw_hash
        set_session(user_id, "awaiting_autodelete", data)
        tg.send_message(chat_id, "Auto-delete the sent file after how long? e.g. 10m, 2h, 1d, or /skip.")
        return

    if state == "awaiting_autodelete":
        seconds = None if text.strip() == "/skip" else parse_duration(text.strip())
        if text.strip() != "/skip" and seconds is None:
            tg.send_message(chat_id, "Couldn't parse that. Use e.g. 10m, 2h, 1d, or /skip.")
            return
        data["auto_delete_seconds"] = seconds
        set_session(user_id, "awaiting_expiry", data)
        tg.send_message(chat_id, "Link expiry? e.g. 1d, 7d, or /skip for a permanent link.")
        return

    if state == "awaiting_expiry":
        seconds = None if text.strip() == "/skip" else parse_duration(text.strip())
        if text.strip() != "/skip" and seconds is None:
            tg.send_message(chat_id, "Couldn't parse that. Use e.g. 1d, 7d, or /skip.")
            return
        data["expires_at"] = (now() + seconds) if seconds else None
        finalize_link(chat_id, user_id, data)
        return

    if state == "awaiting_password_for":
        code = data["code"]
        deliver_code(chat_id, user_id, code, password_attempt=text.strip())
        return

    if state == "adding_to":
        code = data["code"]
        resp = tg.copy_message(DB_CHANNEL_ID, chat_id, message["message_id"])
        result = resp.get("result")
        if result:
            files_col().update_one({"_id": code}, {"$push": {"messages": {"message_id": result["message_id"]}}})
            tg.send_message(chat_id, "Added to the link. Send more, or /done.")
        return


def cmd_done(chat_id, user_id, session):
    if not session:
        tg.send_message(chat_id, "Nothing in progress.")
        return
    state = session["state"]
    data = session.get("data", {})

    if state == "collecting":
        if not data.get("messages"):
            clear_session(user_id)
            tg.send_message(chat_id, "Nothing was sent, cancelled.")
            return
        set_session(user_id, "awaiting_caption", data)
        tg.send_message(chat_id, "Send a caption for this link, or /skip.")
        return

    if state == "adding_to":
        clear_session(user_id)
        tg.send_message(chat_id, "Done — the link now includes the new files.")
        return

    tg.send_message(chat_id, "Nothing to finish here. /cancel to reset.")


def cmd_skip(chat_id, user_id, session):
    # /skip is only meaningful inside the caption/password/autodelete/expiry
    # steps, which already treat the literal text "/skip" specially — this
    # lets /skip work the same as typing the word.
    if not session:
        return
    handle_session_step(
        {"text": "/skip", "chat": {"id": chat_id}, "from": {"id": user_id}}, session, user_id, chat_id
    )


def finalize_link(chat_id, user_id, data):
    code = gen_code()
    files_col().insert_one(
        {
            "_id": code,
            "messages": data["messages"],
            "caption": data.get("caption"),
            "password_hash": data.get("password_hash"),
            "auto_delete_seconds": data.get("auto_delete_seconds"),
            "expires_at": data.get("expires_at"),
            "editable": data.get("editable", False),
            "created_by": user_id,
            "created_at": now(),
            "deleted": False,
            "downloads": 0,
        }
    )
    clear_session(user_id)
    link = deep_link(BOT_USERNAME, code)
    tg.send_message(chat_id, f"Here is your link:\n{link}")
    log(f"\U0001F4E5 New link <code>{code}</code> created by {user_id} ({len(data['messages'])} files)")


# ----------------------------------------------------------------------
# Editing
# ----------------------------------------------------------------------

def cmd_addto(chat_id, user_id, args):
    if not args:
        tg.send_message(chat_id, "Usage: /addto <code>")
        return
    code = args[0]
    doc = files_col().find_one({"_id": code, "deleted": {"$ne": True}})
    if not doc:
        tg.send_message(chat_id, "No such link.")
        return
    if not doc.get("editable"):
        tg.send_message(chat_id, "This link isn't editable (only /special_link links are).")
        return
    set_session(user_id, "adding_to", {"code": code})
    tg.send_message(chat_id, "Send the file(s) to add, then /done.")


def cmd_removefrom(chat_id, args):
    if len(args) < 2:
        tg.send_message(chat_id, "Usage: /removefrom <code> <index>")
        return
    code, idx_raw = args[0], args[1]
    doc = files_col().find_one({"_id": code, "deleted": {"$ne": True}})
    if not doc:
        tg.send_message(chat_id, "No such link.")
        return
    try:
        idx = int(idx_raw) - 1
    except ValueError:
        tg.send_message(chat_id, "Index must be a number.")
        return
    messages = doc.get("messages", [])
    if idx < 0 or idx >= len(messages):
        tg.send_message(chat_id, f"Index out of range (1-{len(messages)}).")
        return
    messages.pop(idx)
    files_col().update_one({"_id": code}, {"$set": {"messages": messages}})
    tg.send_message(chat_id, "Removed.")


def cmd_delete(chat_id, args):
    if not args:
        tg.send_message(chat_id, "Usage: /delete <code>")
        return
    code = args[0]
    res = files_col().update_one({"_id": code}, {"$set": {"deleted": True}})
    tg.send_message(chat_id, "Deactivated." if res.matched_count else "No such link.")


# ----------------------------------------------------------------------
# Search
# ----------------------------------------------------------------------

def cmd_search(chat_id, args):
    if not args:
        tg.send_message(chat_id, "Usage: /search <text>")
        return
    query = " ".join(args)
    cursor = files_col().find(
        {"deleted": {"$ne": True}, "caption": {"$regex": query, "$options": "i"}}
    ).limit(10)
    results = list(cursor)
    if not results:
        tg.send_message(chat_id, "No matches.")
        return
    lines = []
    for doc in results:
        caption = (doc.get("caption") or "(no caption)")[:60]
        lines.append(f"- {caption}\n  {deep_link(BOT_USERNAME, doc['_id'])}")
    tg.send_message(chat_id, "\n".join(lines))


# ----------------------------------------------------------------------
# Broadcast / ban / stats / settings
# ----------------------------------------------------------------------

def cmd_broadcast(chat_id, message):
    reply = message.get("reply_to_message")
    if not reply:
        tg.send_message(chat_id, "Reply to the message you want to broadcast with /broadcast.")
        return
    ok = blocked = deleted = failed = 0
    for u in users_col().find({}, {"_id": 1}):
        resp = tg.copy_message(u["_id"], chat_id, reply["message_id"])
        if resp.get("ok"):
            ok += 1
        else:
            desc = str(resp.get("description", "")).lower()
            if "blocked" in desc:
                blocked += 1
            elif "deactivated" in desc or "not found" in desc:
                deleted += 1
            else:
                failed += 1
    tg.send_message(
        chat_id,
        "Broadcast completed\n"
        f"Successful: {ok}\nBlocked: {blocked}\nDeleted accounts: {deleted}\nFailed: {failed}",
    )


def cmd_ban(chat_id, args):
    if not args:
        tg.send_message(chat_id, "Usage: /ban <user_id>")
        return
    try:
        uid = int(args[0])
    except ValueError:
        tg.send_message(chat_id, "user_id must be numeric.")
        return
    banned_col().update_one({"_id": uid}, {"$set": {"banned_at": now()}}, upsert=True)
    tg.send_message(chat_id, f"Banned {uid}.")


def cmd_unban(chat_id, args):
    if not args:
        tg.send_message(chat_id, "Usage: /unban <user_id>")
        return
    try:
        uid = int(args[0])
    except ValueError:
        tg.send_message(chat_id, "user_id must be numeric.")
        return
    banned_col().delete_one({"_id": uid})
    tg.send_message(chat_id, f"Unbanned {uid}.")


def cmd_stats(chat_id):
    total_users = users_col().count_documents({})
    total_files = files_col().count_documents({"deleted": {"$ne": True}})
    total_downloads = sum(d.get("downloads", 0) for d in files_col().find({}, {"downloads": 1}))
    tg.send_message(
        chat_id,
        f"Total users: {total_users}\nActive links: {total_files}\nTotal downloads: {total_downloads}",
    )


def cmd_settings(chat_id):
    fs_on = force_sub.is_force_sub_enabled()
    maint_on = is_maintenance()
    kb = {
        "inline_keyboard": [
            [{"text": f"Force-Sub: {'ON' if fs_on else 'OFF'}", "callback_data": "toggle:forcesub"}],
            [{"text": f"Maintenance: {'ON' if maint_on else 'OFF'}", "callback_data": "toggle:maintenance"}],
        ]
    }
    tg.send_message(chat_id, "Settings:", reply_markup=kb)


# ----------------------------------------------------------------------
# Callback queries (inline buttons)
# ----------------------------------------------------------------------

def handle_callback(cq: dict):
    data = cq.get("data", "")
    user_id = cq["from"]["id"]
    message = cq["message"]
    chat_id = message["chat"]["id"]

    if data.startswith("checksub:"):
        code = data.split(":", 1)[1]
        missing = force_sub.not_joined_channels(user_id)
        if missing:
            tg.answer_callback_query(cq["id"], "You still haven't joined all the channels.", show_alert=True)
            return
        tg.answer_callback_query(cq["id"], "Thanks! Sending your file...")
        deliver_code(chat_id, user_id, code)
        return

    if data == "help":
        tg.answer_callback_query(cq["id"])
        tg.send_message(chat_id, HELP_TEXT)
        return

    if data == "about":
        tg.answer_callback_query(cq["id"])
        tg.send_message(chat_id, "A simple file-store bot. Share a file, get a link, anyone can fetch it.")
        return

    if data == "opensettings" and is_admin(user_id):
        tg.answer_callback_query(cq["id"])
        cmd_settings(chat_id)
        return

    if data == "openstats" and is_admin(user_id):
        tg.answer_callback_query(cq["id"])
        cmd_stats(chat_id)
        return

    if data.startswith("toggle:") and is_admin(user_id):
        key = data.split(":", 1)[1]
        if key == "forcesub":
            force_sub.set_force_sub_enabled(not force_sub.is_force_sub_enabled())
        elif key == "maintenance":
            settings_col().update_one(
                {"_id": "global"}, {"$set": {"maintenance": not is_maintenance()}}, upsert=True
            )
        tg.answer_callback_query(cq["id"], "Updated.")
        cmd_settings(chat_id)
        return

    tg.answer_callback_query(cq["id"])
