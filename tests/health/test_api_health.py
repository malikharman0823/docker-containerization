"""API liveness and startup health tests.

Distinguishes API liveness (`/` and `/health`) from downstream dependency
readiness (Supabase and Ollama). The current `/health` endpoint reports
process liveness only and does not probe Supabase or Ollama.
"""
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import supabase
from backend.main import app

pytestmark = pytest.mark.health


def test_root_endpoint_reports_running(api_client):
    response = api_client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert "message" in body
    assert body["message"].endswith("running")


def test_health_endpoint_reports_healthy(api_client):
    response = api_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_api_liveness_succeeds_even_when_ollama_is_down(mock_supabase, mock_ollama):
    """API liveness (/health) stays 200 when Ollama is unreachable; /model/health reflects readiness."""
    mock_ollama.side_effect = httpx.ConnectError("ollama unreachable")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/health").json() == {"status": "healthy"}

        model_readiness = client.get("/model/health")
        assert model_readiness.status_code == 200
        assert model_readiness.json()["reachable"] is False
        assert model_readiness.json()["installed"] is False


def test_api_liveness_is_independent_of_post_startup_database_outage(api_client, monkeypatch):
    """Current /health checks process liveness only; DB readiness is exposed by query endpoints."""
    session = supabase.get_client().postgrest.session
    monkeypatch.setattr(session, "request", Mock(side_effect=httpx.ConnectError("db down")))

    # Liveness endpoint still returns 200
    assert api_client.get("/health").status_code == 200
    # Database-backed endpoint accurately reports 503
    assert api_client.get("/sessions").status_code == 503


def test_startup_fails_fast_when_supabase_credentials_missing(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")
    with pytest.raises(RuntimeError, match="SUPABASE_URL and SUPABASE_KEY"), TestClient(app):
        pass
