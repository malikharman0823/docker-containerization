"""Concurrent request benchmarks (offline API concurrency + live AI concurrency)."""
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx
import pytest

from tests.conftest import compute_benchmark_stats

pytestmark = pytest.mark.performance


def test_offline_api_concurrent_requests(api_client, benchmark_recorder):
    concurrency = int(os.getenv("PERF_API_CONCURRENCY", "6"))
    total_requests = int(os.getenv("PERF_API_CONCURRENT_REQUESTS", "24"))
    min_success_pct = float(os.getenv("PERF_API_MIN_SUCCESS_PCT", "100.0"))

    def worker(idx: int) -> tuple[bool, float]:
        t0 = time.perf_counter()
        resp = api_client.get("/health" if idx % 2 == 0 else "/sessions")
        return resp.status_code == 200, time.perf_counter() - t0

    latencies: list[float] = []
    success = 0
    failure = 0
    started = time.perf_counter()

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(worker, i) for i in range(total_requests)]
        for fut in as_completed(futures):
            ok, elapsed = fut.result()
            latencies.append(elapsed)
            if ok:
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
        "offline_api_concurrent_requests",
        {"concurrency": concurrency, **stats},
    )

    assert stats["success_percentage"] >= min_success_pct


@pytest.mark.live_ai
def test_live_ai_concurrent_requests(live_ollama_ready, benchmark_recorder, request):
    concurrency = max(1, int(request.config.getoption("--ai-concurrency")))
    total_requests = max(concurrency, int(request.config.getoption("--ai-requests")))
    timeout_s = float(os.getenv("PERF_AI_TIMEOUT_S", "180"))
    min_success_pct = float(os.getenv("PERF_AI_MIN_SUCCESS_PCT", "90.0"))

    def worker(idx: int) -> tuple[bool, float, int, float]:
        t0 = time.perf_counter()
        try:
            resp = httpx.post(
                f"{live_ollama_ready['base_url']}/api/chat",
                json={
                    "model": live_ollama_ready["model"],
                    "messages": [{"role": "user", "content": f"Compute {idx + 2} + {idx + 3}. Reply with the number."}],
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
            tokens = int(data.get("eval_count") or 0)
            eval_s = float(data.get("eval_duration") or 0) / 1e9
            return bool(content), elapsed, tokens, eval_s
        except Exception:
            return False, time.perf_counter() - t0, 0, 0.0

    latencies: list[float] = []
    success = 0
    failure = 0
    total_tokens = 0
    total_eval_s = 0.0

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(worker, i) for i in range(total_requests)]
        for fut in as_completed(futures):
            ok, elapsed, tokens, eval_s = fut.result()
            latencies.append(elapsed)
            if ok:
                success += 1
                total_tokens += tokens
                total_eval_s += eval_s
            else:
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
        "live_ai_concurrent_requests",
        {"model": live_ollama_ready["model"], "concurrency": concurrency, **stats},
    )

    assert stats["success_percentage"] >= min_success_pct
