"""Offline API latency benchmarks (FastAPI + mocked Supabase/Ollama)."""
import os
import time

import pytest

from tests.conftest import compute_benchmark_stats

pytestmark = pytest.mark.performance


def test_api_health_and_sessions_latency(api_client, benchmark_recorder):
    requests_count = int(os.getenv("PERF_API_REQUESTS", "30"))
    max_p95_ms = float(os.getenv("PERF_API_MAX_P95_MS", "250.0"))

    # Warm-up
    for _ in range(3):
        assert api_client.get("/health").status_code == 200

    latencies: list[float] = []
    success = 0
    failure = 0
    started = time.perf_counter()

    for _ in range(requests_count):
        t0 = time.perf_counter()
        resp = api_client.get("/sessions")
        elapsed = time.perf_counter() - t0
        latencies.append(elapsed)
        if resp.status_code == 200:
            success += 1
        else:
            failure += 1

    total_duration = time.perf_counter() - started
    stats = compute_benchmark_stats(
        latencies,
        total_duration_s=total_duration,
        success_count=success,
        failure_count=failure,
    )
    benchmark_recorder.record_benchmark(
        "offline_api_sessions_latency",
        {"endpoint": "GET /sessions", "threshold_p95_ms": max_p95_ms, **stats},
    )

    assert failure == 0
    assert stats["latency_ms"]["p95"] <= max_p95_ms, (
        f"GET /sessions P95 latency {stats['latency_ms']['p95']}ms exceeded {max_p95_ms}ms"
    )


def test_api_chat_pipeline_latency_offline(api_client, benchmark_recorder):
    requests_count = int(os.getenv("PERF_API_REQUESTS", "20"))
    max_p95_ms = float(os.getenv("PERF_API_MAX_P95_MS", "250.0"))
    sid = api_client.post("/sessions", json={"title": "Latency Bench"}).json()["id"]

    latencies: list[float] = []
    success = 0
    failure = 0
    started = time.perf_counter()

    for i in range(requests_count):
        t0 = time.perf_counter()
        resp = api_client.post(f"/sessions/{sid}/chat", json={"message": f"Benchmark turn {i}"})
        latencies.append(time.perf_counter() - t0)
        if resp.status_code == 200:
            success += 1
        else:
            failure += 1

    total_duration = time.perf_counter() - started
    stats = compute_benchmark_stats(
        latencies,
        total_duration_s=total_duration,
        success_count=success,
        failure_count=failure,
    )
    benchmark_recorder.record_benchmark(
        "offline_api_chat_latency",
        {"endpoint": "POST /sessions/{id}/chat", "threshold_p95_ms": max_p95_ms, **stats},
    )

    assert failure == 0
    assert stats["latency_ms"]["p95"] <= max_p95_ms
