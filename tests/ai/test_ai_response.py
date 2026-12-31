"""AI response generation, empty-response detection, and consistency tests.

Offline tests validate response extraction and empty-response rejection without
requiring a live Ollama server. Live tests (@pytest.mark.live_ai) evaluate the
actual configured Ollama model using structured evaluation cases and record
deterministic vs. heuristic results separately.
"""
import re

import httpx
import pytest

from backend import ollama


def _chat_direct(base_url: str, model: str, messages: list[dict[str, str]], timeout: float = 120.0) -> dict:
    resp = httpx.post(
        f"{base_url}/api/chat",
        json={
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0},
        },
        timeout=httpx.Timeout(timeout, connect=5.0),
        trust_env=False,
    )
    resp.raise_for_status()
    return resp.json()


def test_offline_empty_response_is_rejected_with_502(api_client, mock_ollama):
    """Non-empty response check: whitespace/empty model output must fail with 502."""
    sid = api_client.get("/sessions/current").json()["id"]
    mock_ollama.side_effect = None
    mock_ollama.return_value = httpx.Response(
        200,
        request=httpx.Request("POST", ollama.BASE_URL + "/api/chat"),
        json={"message": {"content": "   "}},
    )

    resp = api_client.post(f"/sessions/{sid}/chat", json={"message": "Say hello"})
    assert resp.status_code == 502
    assert "empty or invalid" in resp.json()["detail"].lower()


@pytest.mark.live_ai
def test_live_basic_response_generation(live_ollama_ready, benchmark_recorder):
    prompt = "What is 17 + 25? Reply with the number only."
    context = [{"role": "user", "content": prompt}]
    data = _chat_direct(live_ollama_ready["base_url"], live_ollama_ready["model"], context)
    content = (data.get("message") or {}).get("content", "").strip()

    has_expected_number = bool(re.search(r"\b42\b", content))
    benchmark_recorder.record_ai_evaluation(
        case_id="basic_arithmetic_42",
        prompt=prompt,
        context=context,
        expected_behavior="Return a non-empty response containing the exact sum 42.",
        evaluation_criteria="Non-empty string AND regex match \\b42\\b (deterministic).",
        actual_response=content,
        passed=bool(content) and has_expected_number,
        evaluation_type="deterministic",
    )

    assert content, "Model returned an empty response"
    assert has_expected_number, f"Expected '42' in response, got: {content!r}"


@pytest.mark.live_ai
def test_live_response_consistency_across_repeated_prompts(live_ollama_ready, benchmark_recorder):
    """Verify deterministic consistency at temperature=0 across repeated identical prompts."""
    prompt = "What is the capital of France? Reply with a single word."
    context = [{"role": "user", "content": prompt}]
    responses = []
    for _ in range(3):
        data = _chat_direct(live_ollama_ready["base_url"], live_ollama_ready["model"], context)
        responses.append((data.get("message") or {}).get("content", "").strip())

    all_non_empty = all(bool(r) for r in responses)
    all_contain_paris = all("paris" in r.lower() for r in responses)
    exact_match_count = len(set(r.lower().strip(".! ") for r in responses))

    benchmark_recorder.record_ai_evaluation(
        case_id="repeated_prompt_consistency",
        prompt=prompt,
        context=context,
        expected_behavior="Consistently identify Paris across 3 repeated calls at temperature=0.",
        evaluation_criteria="All 3 responses non-empty and contain 'paris' (deterministic check); exact normalized uniqueness logged separately.",
        actual_response=" | ".join(responses),
        passed=all_non_empty and all_contain_paris,
        evaluation_type="deterministic",
        notes=f"Distinct normalized outputs across 3 runs: {exact_match_count}",
    )

    assert all_non_empty, f"Received empty response in: {responses}"
    assert all_contain_paris, f"Inconsistent answers across repeated prompts: {responses}"
