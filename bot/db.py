"""
Thin MongoDB wrapper. Reuses the client across warm serverless invocations
(Vercel keeps the process alive between back-to-back requests sometimes),
and reconnects cleanly on a cold start.
"""
import certifi
from pymongo import MongoClient
from .config import MONGO_URI

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=8000,
            tls=True,
            tlsCAFile=certifi.where(),
        )
    return _client


def get_db():
    return _get_client()["filestorebot"]


def files_col():
    return get_db()["files"]


def users_col():
    return get_db()["users"]


def banned_col():
    return get_db()["banned"]


def sessions_col():
    """Per-admin conversation state for multi-step commands (genlink, batch, etc.)."""
    return get_db()["sessions"]


def settings_col():
    return get_db()["settings"]


def stats_col():
    return get_db()["stats"]


def deliveries_col():
    """Tracks messages sent to users that are scheduled for auto-delete."""
    return get_db()["deliveries"]
