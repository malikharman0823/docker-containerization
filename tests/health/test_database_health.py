"""Database connectivity, readiness, and failure-handling health tests."""
from unittest.mock import Mock

import httpx
import pytest

from backend import supabase

pytestmark = pytest.mark.health


def test_database_query_availability_offline(api_client):
    """Verify database-backed endpoints respond when Supabase is reachable."""
    resp = api_client.get("/sessions")
    assert resp.status_code == 200
    sessions = resp.json()
    assert isinstance(sessions, list)
    assert len(sessions) >= 1


def test_database_connection_error_returns_503(api_client, monkeypatch):
    session = supabase.get_client().postgrest.session
    monkeypatch.setattr(session, "request", Mock(side_effect=httpx.ConnectError("connection refused")))

    resp = api_client.get("/sessions")
    assert resp.status_code == 503
    assert resp.json() == {"detail": "Supabase request failed."}


def test_database_timeout_returns_503(api_client, monkeypatch):
    session = supabase.get_client().postgrest.session
    monkeypatch.setattr(session, "request", Mock(side_effect=httpx.ReadTimeout("db timed out")))

    resp = api_client.get("/sessions")
    assert resp.status_code == 503
    assert resp.json() == {"detail": "Supabase request failed."}


def test_supabase_client_lifecycle_uninitialized_error(monkeypatch):
    supabase.close_client()
    with pytest.raises(RuntimeError, match="not initialized"):
        supabase.get_client()


@pytest.mark.integration
def test_live_supabase_connectivity_and_query(test_supabase_credentials, monkeypatch):
    """Live database readiness check against a dedicated test Supabase project."""
    monkeypatch.setenv("SUPABASE_URL", test_supabase_credentials["url"])
    monkeypatch.setenv("SUPABASE_KEY", test_supabase_credentials["key"])
    client = supabase.init_client()
    try:
        sessions_res = client.table("chat_sessions").select("id").limit(1).execute()
        messages_res = client.table("chat_messages").select("id").limit(1).execute()
        assert isinstance(sessions_res.data, list)
        assert isinstance(messages_res.data, list)
    finally:
        supabase.close_client()
