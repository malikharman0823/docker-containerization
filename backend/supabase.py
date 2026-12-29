import os
from pathlib import Path

from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv(Path(__file__).with_name(".env"))
_client: Client | None = None


def init_client() -> Client:
    global _client
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_KEY in backend/.env.")
    try:
        _client = create_client(url, key)
    except Exception:
        raise RuntimeError("Could not initialize Supabase. Check the URL and key.") from None
    return _client


def get_client() -> Client:
    if _client is None:
        raise RuntimeError("Supabase is not initialized.")
    return _client


def close_client() -> None:
    global _client
    if _client is not None:
        if hasattr(_client, "close"):
            _client.close()
        else:
            # The sync SDK exposes separate clients for REST and authentication.
            _client.postgrest.aclose()
            _client.auth.close()
        _client = None
