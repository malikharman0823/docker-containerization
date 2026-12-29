from uuid import uuid4

from .supabase import get_client


class RecordMissing(Exception):
    pass


class DatabaseError(Exception):
    pass


def _execute(query):
    try:
        return query.execute()
    except Exception as exc:
        if getattr(exc, "code", None) == "23503":
            raise RecordMissing("Session not found.") from exc
        raise DatabaseError("Supabase database request failed.") from exc


def _one(query, resource: str) -> dict:
    rows = _execute(query).data
    if not rows:
        raise RecordMissing(f"{resource} not found.")
    return rows[0]


def _all(build_query) -> list[dict]:
    # The Data API can cap responses below the requested page size.
    rows = []
    while True:
        page = _execute(build_query().range(len(rows), len(rows) + 999))
        rows.extend(page.data)
        if not page.data or (page.count is not None and len(rows) >= page.count):
            return rows
        if page.count is None and len(page.data) < 1000:
            return rows


def create_session(title: str, model_name: str) -> dict:
    data = {"id": str(uuid4()), "title": title, "model_name": model_name}
    return _one(get_client().table("chat_sessions").insert(data), "Session")


def get_session(session_id) -> dict:
    query = get_client().table("chat_sessions").select("*").eq("id", str(session_id))
    return _one(query, "Session")


def get_all_sessions() -> list[dict]:
    return _all(lambda: get_client().table("chat_sessions").select("*", count="exact")
                .order("last_activity_at", desc=True).order("id"))


def update_session(session_id, changes: dict) -> dict:
    query = get_client().table("chat_sessions").update(changes).eq("id", str(session_id))
    return _one(query, "Session")


def delete_session(session_id) -> dict:
    query = get_client().table("chat_sessions").delete().eq("id", str(session_id))
    return _one(query, "Session")


def create_message(session_id, role: str, content: str, model_name: str | None = None) -> dict:
    data = {
        "session_id": str(session_id),
        "role": role,
        "content": content,
        "model_name": model_name,
    }
    return _one(get_client().table("chat_messages").insert(data), "Message")


def get_messages(session_id) -> list[dict]:
    get_session(session_id)
    return _all(lambda: get_client().table("chat_messages").select("*", count="exact")
                .eq("session_id", str(session_id)).order("created_at").order("id"))


def update_message(message_id, content: str) -> dict:
    query = get_client().table("chat_messages").update({"content": content})
    return _one(query.eq("id", str(message_id)), "Message")


def delete_message(message_id) -> dict:
    query = get_client().table("chat_messages").delete().eq("id", str(message_id))
    return _one(query, "Message")
