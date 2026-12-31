"""Shared pytest configuration, fixtures, and reporting utilities.

Offline tests run without external credentials or a live Ollama server by
mocking the HTTP transports used by Supabase (PostgREST) and Ollama.
Live AI and integration tests require explicit opt-in via markers, CLI flags,
or environment variables so normal pytest runs never touch live services.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import ollama, supabase
from backend.main import app


# ---------------------------------------------------------------------------
# Pytest CLI options & opt-in gating for live_ai / integration tests
# ---------------------------------------------------------------------------

def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("qa-framework", "Automated QA framework options")
    group.addoption(
        "--run-live-ai",
        action="store_true",
        default=False,
        help="Opt in to running @pytest.mark.live_ai tests against a live Ollama server.",
    )
    group.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="Opt in to running @pytest.mark.integration tests against isolated live services.",
    )
    group.addoption(
        "--ai-requests",
        action="store",
        type=int,
        default=int(os.getenv("PERF_AI_REQUESTS", "3")),
        help="Number of measured requests for live AI latency/concurrency benchmarks.",
    )
    group.addoption(
        "--ai-concurrency",
        action="store",
        type=int,
        default=int(os.getenv("PERF_AI_CONCURRENCY", "2")),
        help="Number of concurrent workers for concurrency benchmarks.",
    )
    group.addoption(
        "--ai-warmup",
        action="store",
        type=int,
        default=int(os.getenv("PERF_AI_WARMUP", "1")),
        help="Number of warm-up requests before measuring AI latency.",
    )
    group.addoption(
        "--benchmark-output",
        action="store",
        default=os.getenv("BENCHMARK_OUTPUT", "test-reports/benchmarks.json"),
        help="Output path for the JSON benchmark & AI evaluation report.",
    )


def _marker_explicitly_selected(config: pytest.Config, marker_name: str) -> bool:
    markexpr = (config.option.markexpr or "").strip()
    if not markexpr:
        return False
    # Treat `-m "not live_ai"` as NOT opting in, while `-m live_ai` or
    # `-m "performance or live_ai"` opts in explicitly.
    cleaned = re.sub(rf"\bnot\s+{re.escape(marker_name)}\b", "", markexpr)
    return bool(re.search(rf"\b{re.escape(marker_name)}\b", cleaned))


def _live_ai_enabled(config: pytest.Config) -> bool:
    return (
        bool(config.getoption("--run-live-ai"))
        or os.getenv("RUN_LIVE_AI", "").lower() in {"1", "true", "yes"}
        or _marker_explicitly_selected(config, "live_ai")
    )


def _integration_enabled(config: pytest.Config) -> bool:
    return (
        bool(config.getoption("--run-integration"))
        or os.getenv("RUN_INTEGRATION", "").lower() in {"1", "true", "yes"}
        or _marker_explicitly_selected(config, "integration")
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    skip_live_ai = pytest.mark.skip(
        reason="Live AI tests require opt-in: pass -m live_ai, --run-live-ai, or set RUN_LIVE_AI=1"
    )
    skip_integration = pytest.mark.skip(
        reason="Integration tests require opt-in: pass -m integration, --run-integration, or set RUN_INTEGRATION=1"
    )

    allow_live_ai = _live_ai_enabled(config)
    allow_integration = _integration_enabled(config)

    for item in items:
        if "live_ai" in item.keywords and not allow_live_ai:
            item.add_marker(skip_live_ai)
        if "integration" in item.keywords and not allow_integration:
            item.add_marker(skip_integration)


# ---------------------------------------------------------------------------
# Secret redaction & benchmark statistics helpers
# ---------------------------------------------------------------------------

_SECRET_PATTERNS = [
    re.compile(r"sb_secret_[A-Za-z0-9_\-]+"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?i)(SUPABASE_KEY|API_KEY|SECRET|TOKEN)\s*[=:]\s*\S+"),
]


def redact_secrets(text: str, extra_secrets: list[str] | None = None) -> str:
    """Remove known secret patterns and explicit secret values from text."""
    sanitized = text
    for secret in extra_secrets or []:
        if secret and len(secret) >= 4:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    for env_name in ("SUPABASE_KEY", "TEST_SUPABASE_KEY"):
        val = os.getenv(env_name, "").strip()
        if val and len(val) >= 4:
            sanitized = sanitized.replace(val, "[REDACTED]")
    for pattern in _SECRET_PATTERNS:
        sanitized = pattern.sub("[REDACTED]", sanitized)
    return sanitized


def percentile(values: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile (0-100) from a non-empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def compute_benchmark_stats(
    latencies_s: list[float],
    *,
    total_duration_s: float,
    success_count: int,
    failure_count: int,
    total_tokens: int | None = None,
    eval_duration_s: float | None = None,
) -> dict[str, Any]:
    """Compute standard latency, success-rate, throughput, and token metrics."""
    total_requests = success_count + failure_count
    success_rate = (success_count / total_requests * 100.0) if total_requests else 0.0
    rps = (total_requests / total_duration_s) if total_duration_s > 0 else 0.0

    stats: dict[str, Any] = {
        "total_requests": total_requests,
        "successful_requests": success_count,
        "failed_requests": failure_count,
        "success_percentage": round(success_rate, 2),
        "total_duration_s": round(total_duration_s, 6),
        "requests_per_second": round(rps, 3),
        "latency_ms": {
            "avg": round((sum(latencies_s) / len(latencies_s)) * 1000, 3) if latencies_s else 0.0,
            "min": round(min(latencies_s) * 1000, 3) if latencies_s else 0.0,
            "max": round(max(latencies_s) * 1000, 3) if latencies_s else 0.0,
            "p50": round(percentile(latencies_s, 50) * 1000, 3) if latencies_s else 0.0,
            "p95": round(percentile(latencies_s, 95) * 1000, 3) if latencies_s else 0.0,
            "p99": round(percentile(latencies_s, 99) * 1000, 3) if latencies_s else 0.0,
        },
    }

    if total_tokens is not None and eval_duration_s and eval_duration_s > 0:
        stats["total_eval_tokens"] = total_tokens
        stats["tokens_per_second"] = round(total_tokens / eval_duration_s, 3)
    else:
        stats["tokens_per_second"] = None

    return stats


# ---------------------------------------------------------------------------
# Session-level JSON report & test execution summary hook
# ---------------------------------------------------------------------------

class BenchmarkRecorder:
    """Collects benchmark runs and structured AI evaluations for JSON export."""

    def __init__(self, output_path: str) -> None:
        self.output_path = Path(output_path)
        self.benchmarks: list[dict[str, Any]] = []
        self.ai_evaluations: list[dict[str, Any]] = []
        self.started_at = time.perf_counter()
        self.counts = {"passed": 0, "failed": 0, "skipped": 0}

    def record_benchmark(self, name: str, payload: dict[str, Any]) -> None:
        self.benchmarks.append(
            {
                "name": name,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                **payload,
            }
        )

    def record_ai_evaluation(
        self,
        *,
        case_id: str,
        prompt: str,
        context: list[dict[str, str]],
        expected_behavior: str,
        evaluation_criteria: str,
        actual_response: str,
        passed: bool,
        evaluation_type: str = "deterministic",
        notes: str = "",
    ) -> dict[str, Any]:
        entry = {
            "case_id": case_id,
            "prompt": redact_secrets(prompt),
            "context": [
                {"role": m["role"], "content": redact_secrets(m["content"])}
                for m in context
            ],
            "expected_behavior": expected_behavior,
            "evaluation_criteria": evaluation_criteria,
            "actual_response": redact_secrets(actual_response),
            "passed": passed,
            "evaluation_type": evaluation_type,
            "notes": notes,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        self.ai_evaluations.append(entry)
        return entry

    def write_report(self) -> None:
        if not self.benchmarks and not self.ai_evaluations:
            return
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        duration_s = round(time.perf_counter() - self.started_at, 3)
        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "execution_summary": {
                "duration_s": duration_s,
                "passed": self.counts["passed"],
                "failed": self.counts["failed"],
                "skipped": self.counts["skipped"],
            },
            "benchmarks": self.benchmarks,
            "ai_evaluations": self.ai_evaluations,
        }
        serialized = redact_secrets(json.dumps(report, indent=2))
        self.output_path.write_text(serialized, encoding="utf-8")


_RECORDER_KEY = pytest.StashKey[BenchmarkRecorder]()


def pytest_configure(config: pytest.Config) -> None:
    output_path = config.getoption("--benchmark-output")
    config.stash[_RECORDER_KEY] = BenchmarkRecorder(output_path)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    # Tracked via terminal/session finish hook using config stash where available.
    pass


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    recorder = session.config.stash.get(_RECORDER_KEY, None)
    if recorder is None:
        return
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    if tr is not None:
        recorder.counts["passed"] = len(tr.stats.get("passed", []))
        recorder.counts["failed"] = len(tr.stats.get("failed", []))
        recorder.counts["skipped"] = len(tr.stats.get("skipped", []))
    recorder.write_report()


@pytest.fixture(scope="session")
def benchmark_recorder(request: pytest.FixtureRequest) -> BenchmarkRecorder:
    return request.config.stash[_RECORDER_KEY]


# ---------------------------------------------------------------------------
# Offline Mock Supabase & Mock Ollama fixtures (no external services required)
# ---------------------------------------------------------------------------

def build_mock_supabase_transport(
    sessions: dict[str, dict[str, Any]],
    messages: dict[str, dict[str, Any]],
    *,
    page_size: int = 2,
) -> Callable[[httpx.Request], httpx.Response]:
    """Create an in-memory PostgREST transport matching the project SQL schema."""
    tables = {"chat_sessions": sessions, "chat_messages": messages}

    def handle(request: httpx.Request) -> httpx.Response:
        table_name = request.url.path.split("/")[-1]
        if table_name not in tables:
            return httpx.Response(404, json={"message": f"Unknown table {table_name}"})
        table = tables[table_name]
        params = request.url.params

        if request.method == "POST":
            payload = json.loads(request.content)
            now = datetime.now(timezone.utc).isoformat()
            row = {"id": str(uuid4()), "metadata": {}, **payload}
            if table is sessions:
                row.setdefault("status", "active")
                row.setdefault("started_at", now)
                row.setdefault("last_activity_at", now)
                row.setdefault("ended_at", None)
            else:
                sid = row.get("session_id")
                if sid not in sessions:
                    return httpx.Response(
                        409,
                        json={
                            "code": "23503",
                            "message": "insert or update on table chat_messages violates foreign key constraint",
                        },
                    )
                row.setdefault("created_at", now)
                sessions[sid]["last_activity_at"] = now
            table[row["id"]] = row
            return httpx.Response(201, json=[row])

        rows = list(table.values())
        for key in ("id", "session_id"):
            if key in params:
                rows = [r for r in rows if params[key] == "eq." + str(r[key])]

        if request.method == "GET":
            order = params.get("order", "")
            if order.startswith("last_activity_at.desc"):
                rows.sort(key=lambda r: (r["last_activity_at"], r["id"]), reverse=True)
            elif order.startswith("created_at"):
                rows.sort(key=lambda r: (r["created_at"], r["id"]))
            offset = int(params.get("offset", 0))
            page = rows[offset : offset + page_size]
            return httpx.Response(
                200,
                json=page,
                headers={"Content-Range": f"*/{len(rows)}"},
            )

        for row in rows:
            if request.method == "PATCH":
                row.update(json.loads(request.content))
                if table is messages and row["session_id"] in sessions:
                    sessions[row["session_id"]]["last_activity_at"] = datetime.now(
                        timezone.utc
                    ).isoformat()
            elif request.method == "DELETE":
                del table[row["id"]]
                if table is sessions:
                    for msg_id, msg in list(messages.items()):
                        if msg["session_id"] == row["id"]:
                            del messages[msg_id]
        return httpx.Response(200, json=rows)

    return handle


@pytest.fixture
def mock_supabase(monkeypatch: pytest.MonkeyPatch) -> dict[str, dict[str, Any]]:
    """Isolated in-memory Supabase database fixture (offline)."""
    monkeypatch.setenv("SUPABASE_URL", "https://offline-test.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "offline-test-key-not-a-real-secret")
    sessions: dict[str, dict[str, Any]] = {}
    messages: dict[str, dict[str, Any]] = {}
    handle = build_mock_supabase_transport(sessions, messages)

    original_create = supabase.create_client

    def connect(url: str, key: str):
        client = original_create(url, key)
        client.postgrest.session.close()
        client.postgrest.session = httpx.Client(transport=httpx.MockTransport(handle))
        return client

    monkeypatch.setattr(supabase, "create_client", connect)
    return {"chat_sessions": sessions, "chat_messages": messages}


@pytest.fixture
def mock_ollama(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Isolated mock Ollama HTTP fixture (offline)."""

    def respond(method: str, url: str, **kwargs: Any) -> httpx.Response:
        req = httpx.Request(method, url)
        if method == "GET" and url.endswith("/api/tags"):
            data: dict[str, Any] = {"models": [{"name": ollama.MODEL}]}
        elif method == "POST" and url.endswith("/api/chat"):
            data = {"message": {"content": "Mock assistant response"}}
        else:
            return httpx.Response(404, request=req, json={"error": "not found"})
        return httpx.Response(200, request=req, json=data)

    mock = Mock(side_effect=respond)
    monkeypatch.setattr(ollama.httpx, "request", mock)
    return mock


@pytest.fixture
def api_client(mock_supabase, mock_ollama):
    """FastAPI TestClient with mocked Supabase and mocked Ollama."""
    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------------------
# Live Ollama & Live Integration configuration fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def live_ollama_url() -> str:
    return os.getenv("LIVE_OLLAMA_BASE_URL", os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")


@pytest.fixture(scope="session")
def live_ollama_model() -> str:
    return os.getenv("LIVE_OLLAMA_MODEL", os.getenv("OLLAMA_MODEL", ollama.MODEL))


@pytest.fixture
def live_ollama_ready(live_ollama_url: str, live_ollama_model: str) -> dict[str, str]:
    """Verify live Ollama is reachable and the configured model is installed."""
    try:
        resp = httpx.get(f"{live_ollama_url}/api/tags", timeout=5.0, trust_env=False)
        resp.raise_for_status()
        models = [m.get("name", "") for m in resp.json().get("models", []) if isinstance(m, dict)]
    except Exception as exc:
        pytest.fail(
            f"Live Ollama is not reachable at {live_ollama_url}: {type(exc).__name__}: {exc}"
        )

    if live_ollama_model not in models and f"{live_ollama_model}:latest" not in models:
        pytest.fail(
            f"Configured Ollama model '{live_ollama_model}' is not installed at {live_ollama_url}. "
            f"Available models: {models}"
        )
    return {"base_url": live_ollama_url, "model": live_ollama_model}


@pytest.fixture
def test_supabase_credentials() -> dict[str, str]:
    """Dedicated test-only Supabase credentials; never falls back to production .env."""
    url = os.getenv("TEST_SUPABASE_URL", "").strip()
    key = os.getenv("TEST_SUPABASE_KEY", "").strip()
    if not url or not key:
        pytest.skip(
            "Dedicated TEST_SUPABASE_URL and TEST_SUPABASE_KEY environment variables are required "
            "for live database integration tests (production backend/.env is intentionally not used)."
        )
    return {"url": url, "key": key}
