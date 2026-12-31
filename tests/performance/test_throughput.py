"""Throughput benchmarks measuring sustained requests/sec and AI tokens/sec."""
import os
import time

import httpx
import pytest

from tests.conftest import compute_benchmark_stats

pytestmark = pytest.mark.performance


def test_offline_api_throughput(api_client, benchmark_recorder):
    total_requests = int(os.getenv("PERF_THROUGHPUT_REQUESTS", "50"))
    min_rps = float(os.getenv("PERF_API_MIN_RPS", "5.0"))

    latencies: list[float] = []
    success = 0
    failure = 0

    started = time.perf_counter()
    for _ in range(total_requests):
        t0 = time.perf_counter()
        resp = api_client.get("/health")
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
        "offline_api_throughput",
        {"endpoint": "GET /health", "min_rps": min_rps, **stats},
    )

    assert failure == 0
    assert stats["requests_per_second"] >= min_rps


@pytest.mark.live_ai
def test_live_ai_throughput(live_ollama_ready, benchmark_recorder, request):
    total_requests = max(1, int(request.config.getoption("--ai-requests")))
    timeout_s = float(os.getenv("PERF_AI_TIMEOUT_S", "120"))
    min_success_pct = float(os.getenv("PERF_AI_MIN_SUCCESS_PCT", "95.0"))

    latencies: list[float] = []
    success = 0
    failure = 0
    total_tokens = 0
    total_eval_s = 0.0

    started = time.perf_counter()
    for i in range(total_requests):
        t0 = time.perf_counter()
        try:
            resp = httpx.post(
                f"{live_ollama_ready['base_url']}/api/chat",
                json={
                    "model": live_ollama_ready["model"],
                    "messages": [{"role": "user", "content": f"Name one programming language (#{i + 1})."}],
                    "stream": False,
                    "options": {"temperature": 0},
                },
                timeout=httpx.Timeout(timeout_s, connect=5.0),
                trust_env=False,
            )
            elapsed = time.perf_counter() - t0
            resp.raise_for_status()
            data = resp.json()
            content = ((data.get("message") or {}).get("content") or "").strip()
            latencies.append(elapsed)
            if content:
                success += 1
                total_tokens += int(data.get("eval_count") or 0)
                total_eval_s += float(data.get("eval_duration") or 0) / 1e9
            else:
                failure += 1
        except Exception:
            latencies.append(time.perf_counter() - t0)
            failure += 1
    total_duration = time.perf_counter() - started

    stats = compute_benchmark_stats(
        latencies,
        total_duration_s=total_duration,
        success_count=success,
        failure_count=failure,
        total_tokens=total_tokens if total_tokens > 0 else None,
        eval_duration_s=total_eval_s if total_eval_s > 0 else None,
    )
    benchmark_recorder.record_benchmark(
        "live_ai_throughput",
        {"model": live_ollama_ready["model"], **stats},
    )

    assert stats["success_percentage"] >= min_success_pct
