"""Live Supabase database integration tests (opt-in, dedicated test DB only).

Never runs against production credentials: requires TEST_SUPABASE_URL and
TEST_SUPABASE_KEY plus explicit integration opt-in (`-m integration`,
`--run-integration`, or `RUN_INTEGRATION=1`). All created rows are cleaned up
in `finally` blocks.
"""
from uuid import uuid4

import pytest

from backend import functions as db
from backend import supabase

pytestmark = pytest.mark.integration


@pytest.fixture
def live_test_supabase(test_supabase_credentials, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", test_supabase_credentials["url"])
    monkeypatch.setenv("SUPABASE_KEY", test_supabase_credentials["key"])
    client = supabase.init_client()
    try:
        yield client
    finally:
        supabase.close_client()


def test_live_session_and_message_persistence_and_cascade(live_test_supabase):
    tag = f"qa-integration-{uuid4().hex[:8]}"
    session_id = None
    try:
        created = db.create_session(tag, "qa-test-model")
        session_id = created["id"]
        assert created["title"] == tag

        fetched = db.get_session(session_id)
        assert fetched["id"] == session_id

        updated = db.update_session(session_id, {"title": f"{tag}-renamed"})
        assert updated["title"] == f"{tag}-renamed"

        m1 = db.create_message(session_id, "user", "Integration message 1")
        m2 = db.create_message(session_id, "assistant", "Integration reply 1", "qa-test-model")
        history = db.get_messages(session_id)
        assert [m["id"] for m in history] == [m1["id"], m2["id"]]

        edited = db.update_message(m1["id"], "Integration message 1 (edited)")
        assert edited["content"] == "Integration message 1 (edited)"

        db.delete_message(m2["id"])
        assert [m["id"] for m in db.get_messages(session_id)] == [m1["id"]]

        # Cascade deletion should remove remaining messages with the session.
        db.delete_session(session_id)
        deleted_id = session_id
        session_id = None

        with pytest.raises(db.RecordMissing):
            db.get_session(deleted_id)

        remaining = (
            live_test_supabase.table("chat_messages")
            .select("id")
            .eq("session_id", deleted_id)
            .execute()
            .data
        )
        assert remaining == []
    finally:
        if session_id is not None:
            try:
                db.delete_session(session_id)
            except Exception:
                pass


def test_live_database_unavailable_raises_database_error(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("SUPABASE_KEY", "invalid-key-for-unreachable-host")
    supabase.init_client()
    try:
        with pytest.raises(db.DatabaseError):
            db.get_all_sessions()
    finally:
        supabase.close_client()
