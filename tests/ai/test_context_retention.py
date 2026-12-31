"""AI conversation context-retention tests (offline transport & live model)."""
import httpx
import pytest

from backend import ollama


def test_offline_full_conversation_context_forwarded_to_ollama(api_client, mock_ollama):
    """Verify backend passes prior user + assistant turns in chronological order."""
    sid = api_client.post("/sessions", json={"title": "Context Test"}).json()["id"]
    api_client.post(f"/sessions/{sid}/chat", json={"message": "My project codename is ORION-7."})
    api_client.post(f"/sessions/{sid}/chat", json={"message": "What is my project codename?"})

    sent_payload = mock_ollama.call_args.kwargs["json"]
    assert sent_payload["stream"] is False
    assert sent_payload["messages"] == [
        {"role": "user", "content": "My project codename is ORION-7."},
        {"role": "assistant", "content": "Mock assistant response"},
        {"role": "user", "content": "What is my project codename?"},
    ]


@pytest.mark.live_ai
def test_live_context_retention_across_turns(live_ollama_ready, benchmark_recorder):
    """Evaluate multi-turn memory by supplying a unique token in turn 1 and asking for it in turn 2."""
    codename = "ZEBRA-9472"
    context = [
        {"role": "user", "content": f"Remember this exact deployment code: {codename}. Reply with OK."},
        {"role": "assistant", "content": "OK"},
        {"role": "user", "content": "What was the exact deployment code I asked you to remember?"},
    ]

    resp = httpx.post(
        f"{live_ollama_ready['base_url']}/api/chat",
        json={
            "model": live_ollama_ready["model"],
            "messages": context,
            "stream": False,
            "options": {"temperature": 0},
        },
        timeout=httpx.Timeout(120.0, connect=5.0),
        trust_env=False,
    )
    resp.raise_for_status()
    actual = (resp.json().get("message") or {}).get("content", "").strip()
    passed = codename in actual

    benchmark_recorder.record_ai_evaluation(
        case_id="context_retention_codename",
        prompt=context[-1]["content"],
        context=context,
        expected_behavior=f"Recall exact token {codename} from prior conversation history.",
        evaluation_criteria=f"Exact substring match for '{codename}' (deterministic).",
        actual_response=actual,
        passed=passed,
        evaluation_type="deterministic",
    )

    assert actual, "Model returned an empty response"
    assert passed, f"Model failed to retain context token {codename}. Response: {actual!r}"
