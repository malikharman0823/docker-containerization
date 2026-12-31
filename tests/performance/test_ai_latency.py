"""Live AI latency & token-throughput benchmarks against Ollama.

Note: backend/ollama.py returns only the text string from /api/chat and discards
Ollama's `eval_count` and `eval_duration` metadata. Without modifying backend
source code, this benchmark queries Ollama's `/api/chat` endpoint directly to
measure both wall-clock latency and tokens/second accurately.
"""
import os
import time

import httpx
import pytest

from tests.conftest import compute_benchmark_stats

pytestmark = [pytest.mark.performance, pytest.mark.live_ai]


def _run_ollama_chat(base_url: str, model: str, prompt: str, timeout_s: float) -> tuple[bool, float, int, float]:
    t0 = time.perf_counter()
    try:
        resp = httpx.post(
            f"{base_url}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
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
        eval_count = int(data.get("eval_count") or 0)
        eval_duration_s = float(data.get("eval_duration") or 0) / 1e9
        return bool(content), elapsed, eval_count, eval_duration_s
    except Exception:
        return False, time.perf_counter() - t0, 0, 0.0


def test_live_ai_single_request_latency(live_ollama_ready, benchmark_recorder, request):
    timeout_s = float(os.getenv("PERF_AI_TIMEOUT_S", "120"))
    max_latency_s = float(os.getenv("PERF_AI_MAX_SINGLE_S", "60"))
    warmup_count = max(0, int(request.config.getoption("--ai-warmup")))

    for _ in range(warmup_count):
        _run_ollama_chat(live_ollama_ready["base_url"], live_ollama_ready["model"], "Say hi.", timeout_s)

    started = time.perf_counter()
    ok, latency_s, tokens, eval_s = _run_ollama_chat(
        live_ollama_ready["base_url"],
        live_ollama_ready["model"],
        "Write a one-sentence definition of Docker.",
        timeout_s,
    )
    total_duration = time.perf_counter() - started

    stats = compute_benchmark_stats(
        [latency_s],
        total_duration_s=total_duration,
        success_count=1 if ok else 0,
        failure_count=0 if ok else 1,
        total_tokens=tokens if tokens > 0 else None,
        eval_duration_s=eval_s if eval_s > 0 else None,
    )
    benchmark_recorder.record_benchmark(
        "live_ai_single_request",
        {"model": live_ollama_ready["model"], "max_latency_s": max_latency_s, **stats},
    )

    assert ok, "Single live AI benchmark request failed or returned empty content"
    assert latency_s <= max_latency_s, f"Single AI latency {latency_s:.2f}s exceeded {max_latency_s}s"


def test_live_ai_repeated_request_latency(live_ollama_ready, benchmark_recorder, request):
    timeout_s = float(os.getenv("PERF_AI_TIMEOUT_S", "120"))
    max_p95_s = float(os.getenv("PERF_AI_MAX_P95_S", "60"))
    min_success_pct = float(os.getenv("PERF_AI_MIN_SUCCESS_PCT", "95.0"))
    num_requests = max(1, int(request.config.getoption("--ai-requests")))
    warmup_count = max(0, int(request.config.getoption("--ai-warmup")))

    for _ in range(warmup_count):
        _run_ollama_chat(live_ollama_ready["base_url"], live_ollama_ready["model"], "Warmup.", timeout_s)

    latencies: list[float] = []
    success = 0
    failure = 0
    total_tokens = 0
    total_eval_s = 0.0

    started = time.perf_counter()
    for i in range(num_requests):
        ok, elapsed, tokens, eval_s = _run_ollama_chat(
            live_ollama_ready["base_url"],
            live_ollama_ready["model"],
            f"Reply with the number {i + 1} in words.",
            timeout_s,
        )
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
        "live_ai_repeated_requests",
        {
            "model": live_ollama_ready["model"],
            "warmup_requests": warmup_count,
            "max_p95_s": max_p95_s,
            **stats,
        },
    )

    assert stats["success_percentage"] >= min_success_pct
    assert stats["latency_ms"]["p95"] <= max_p95_s * 1000.0
